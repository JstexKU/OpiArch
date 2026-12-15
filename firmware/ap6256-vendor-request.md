# Vendor request — draft, not sent

Contact form: https://www.ampak.com.tw/contact-us

Subject: Redistribution permission for AP6256 firmware in OpiArch Linux

Hello,

I maintain OpiArch, an independent GPL-3.0 Linux distribution targeting the Orange Pi 3B v2.1. The board's SDIO Wi-Fi driver identifies BCM4345/9 and its Bluetooth driver identifies BCM4345C5. Your public partnership table lists AP6256 under SYN43456.

We would like to distribute a separate, unmodified non-free firmware package and optionally include it in SD images, solely for compatible hardware. The candidate files from Armbian firmware (revision 5c2a0a4b2f438a2dcb60720face971d263286d8b) are:

| File | SHA256 |
| --- | --- |
| brcmfmac43456-sdio.bin | 3167956a7b2cffc4cfcaf6a282b95728c529eebef18a5d9e6d9ff32de32cc67c |
| brcmfmac43456-sdio.clm_blob | 2dbd7d22fc9af0eb560ceab45b19646d211bc7b34a1dd00c6bfac5dd6ba25e8a |
| brcmfmac43456-sdio.txt | 66c71eb53b47c49d42386b66735134578640b0946f3f46e44f384fef5aacfd9e |
| BCM4345C5.hcd | f67164f0eda8d4ca96305e177a61542bf8b470f2f1c456b66fe8c660650f1c7a |

Could you confirm whether each exact file is covered by a license allowing redistribution in an independent Linux distribution, including binary packages and disk images, and provide the applicable license/copyright notices? If these are not approved, can you provide a supported replacement Wi-Fi firmware, CLM, board-appropriate NVRAM and Bluetooth HCD with explicit redistribution terms for the Orange Pi 3B v2.1, or direct us to the appropriate rights holder?

We do not intend to modify proprietary firmware or regulatory parameters. We will preserve the required terms and notices and test replacements before distribution. We have not published these four blobs.

Thank you,
OpiArch project
https://github.com/JstexKU/OpiArch

Before sending: the maintainer should verify the four SHA256 values on the actual board. If different, update the description and hashes; the table currently identifies public candidates, not verified on-device bytes. No contact submission has been made.

## Routing for the three recipients

- AMPAK, https://www.ampak.com.tw/contact-us — ask for the validated AP6256 production bundle, including the board NVRAM supplier and the grant for each listed SHA256.
- Synaptics, https://www.synaptics.com/contact — ask the wireless IoT team to confirm whether the exact Wi-Fi binary and CLM may be shipped in public binary packages and disk images outside linux-firmware, and who can clear the exact Bluetooth HCD.
- Orange Pi support, https://orangepi.net/contact.html — ask support to route to Xunlong engineering for the exact Orange Pi 3B v2.1 NVRAM, its copyright and license, and any OEM terms applicable to distributing the kit through OpiArch.
