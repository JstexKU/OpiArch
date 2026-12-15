# SPDX-License-Identifier: GPL-3.0-only
"""OpiArch management for local terminals, SSH and JSON consumers."""
import argparse
import json
import os
import subprocess
import sys

from .core import Error, EXIT, VERSION, response
from .registry import MODULES, dispatch


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Error("INVALID_ARGUMENT")


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--json", action="store_true", help="emit the versioned response envelope")
    parser.add_argument("module", choices=("modules", "capabilities", *MODULES))
    parser.add_argument("operation", nargs="?", default="status")
    parser.add_argument("--profile", default=argparse.SUPPRESS)
    parser.add_argument("--group", dest="groups", action="append", default=argparse.SUPPRESS)
    parser.add_argument("--confirm", dest="token", default=argparse.SUPPRESS, metavar="PLAN_TOKEN")
    parser.add_argument("--install", action="store_true", default=argparse.SUPPRESS)
    parser.add_argument("--polkit", action="store_true", default=argparse.SUPPRESS)
    parser.add_argument("--interactive", action="store_true", default=argparse.SUPPRESS)
    for name in ("host", "locale", "timezone", "keymap", "setting", "value", "output", "device", "package", "action", "snapshot", "title", "description", "preset", "path", "source", "medium", "scenario", "sha256"):
        parser.add_argument("--" + name, default=argparse.SUPPRESS)
    parser.add_argument("--channel", choices=("testing", "stable", "disabled"), default=argparse.SUPPRESS)
    parser.add_argument("--generation", type=int, default=argparse.SUPPRESS)
    parser.add_argument("--allow-older", action="store_true", default=argparse.SUPPRESS)
    parser.add_argument("--settings", default=argparse.SUPPRESS)
    parser.add_argument("--size", type=int, default=argparse.SUPPRESS)
    parser.add_argument("--boot-mib", type=int, default=argparse.SUPPRESS)
    parser.add_argument("--seconds", type=int, default=argparse.SUPPRESS)
    parser.add_argument("--format", choices=("txt", "json"), default=argparse.SUPPRESS)

    argv = list(sys.argv[1:] if argv is None else argv)
    machine = "--json" in argv
    module = operation = None
    try:
        args = vars(parser.parse_args(argv))
        module, operation = args.pop("module"), args.pop("operation")
        args.pop("json")
        if "settings" in args:
            value = args["settings"]
            if len(value) > 8192:
                raise Error("INVALID_ARGUMENT")
            try:
                args["settings"] = json.loads(value)
            except ValueError:
                raise Error("INVALID_ARGUMENT") from None
        if module == "desktop" and operation in {"plan", "apply"}:
            args.setdefault("groups", [])
        if module == "diagnostics" and operation in {"report", "export"}:
            allowed = {"format", "output"} if operation == "export" else {"format"}
            if args.keys() - allowed or (operation == "export" and not args.get("output")):
                raise Error("INVALID_ARGUMENT")
        data = dispatch(module, operation, args)
        if module == "bootloader" and operation == "local-plan":
            from .spi_policy import summary
            data["summary"] = {lang: summary(data, lang) for lang in ("ru", "en")}
        if module == "storage" and operation.startswith("switch-"):
            from .boot_manager import summary
            data["summary"] = {lang: summary(data, lang) for lang in ("ru", "en")}
        if machine:
            print(json.dumps(response(module, operation, data=data), ensure_ascii=False))
        elif module == "diagnostics" and operation == "report" and "report" in data:
            print(data["report"], end="")
        else:
            if ((module == "storage" and operation.startswith("switch-")) or
                    (module == "bootloader" and operation == "local-plan")):
                lang = "ru" if (os.getenv("LANGUAGE") or os.getenv("LC_ALL") or os.getenv("LANG", "")).startswith("ru") else "en"
                print(data.pop("summary")[lang])
            print(json.dumps(data, ensure_ascii=False, indent=2))
            if module == "storage" and sys.stdin.isatty() and isinstance(data, dict):
                if operation == "live-apply" and data.get("next_boot"):
                    print("NVMe → sudo " + data["next_boot"])
                if operation == "switch-apply" and data.get("requires_reboot"):
                    if input("Reboot now / Перезагрузить сейчас? [y/N] ").strip().lower() in {"y", "д"}:
                        subprocess.run(["/usr/bin/systemctl", "reboot"], check=True)
        return 0
    except (TypeError, KeyError):
        # Invalid operation parameters are never interpolated into output.
        error = Error("INVALID_ARGUMENT")
    except Error as exc:
        error = exc
    except subprocess.TimeoutExpired:
        error = Error("TIMEOUT")
    except KeyboardInterrupt:
        error = Error("CANCELLED")
    except (OSError, ValueError, subprocess.SubprocessError):
        error = Error("OPERATION_FAILED")
    result = response(module, operation, error=error)
    if machine:
        print(json.dumps(result, ensure_ascii=False))
    else:
        lang = "ru" if (os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or
                        os.environ.get("LANG", "")).startswith("ru") else "en"
        print(f'{error.code}: {result["error"]["message"][lang]}', file=sys.stderr)
        if error.detail:
            print(error.detail[lang], file=sys.stderr)
        if error.data:
            print(json.dumps(error.data, ensure_ascii=False, indent=2), file=sys.stderr)
    return EXIT[error.code]


if __name__ == "__main__":
    sys.exit(main())
