# Desktop preview downloads

Sign in to GitHub and download a ZIP from [the native build](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48949663122) for commit 3c13c52bbd522547057baa08687fe03c02384edb. These temporary artifacts expire 26 December 2026. They contain the earlier **local manifest verification preview** from #125. The shared dashboard and customer application execution are outside that build.

| Platform | ZIP download | SHA-256 of ZIP |
|---|---|---|
| Windows x64 | [Workflo-Setup-x64.exe](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48949663122/artifacts/16606316397) | `8882ff59e1c400b0087b71d5ed80c6c4c1b3209cbfb6b80fcd7159fea6b52f0b` |
| macOS Apple silicon | [Workflo-arm64.dmg](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48949663122/artifacts/16606397978) | `ef79f9c859d14a8605cc435272977646d42ce4fc23a251a9751669b3fbff3a1a` |

Check the downloaded ZIP before extracting. On Windows use `Get-FileHash .\Workflo-Windows-X64.zip -Algorithm SHA256`. On macOS use `shasum -a 256 Workflo-macOS-ARM64.zip`. Stop on a mismatch. GitHub artifact digests do not establish publisher signing or notarization. Use an isolated evaluation machine and synthetic repositories. Respect operating system protections.

For public distribution, wait for approved signed and notarized installers with checksums on [GitHub Releases](https://github.com/Kshitij-Tripathi87/workflo/releases). No public release is authorized here.
