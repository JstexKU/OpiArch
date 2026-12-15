# Opt-in OpiArch Violet prompt. No automatic Fastfetch/MOTD output.
if status is-interactive; and type -q starship; and not functions -q __starship_prompt
    starship init fish | source
end
