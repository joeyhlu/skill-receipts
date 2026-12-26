Skill Receipts for Windows 10 and 11 (64-bit).

- **SkillReceipts-Setup.exe** installs it for your account. No administrator needed.
- **SkillReceipts-Windows.zip** is the same app without an installer. Unpack it and open `SkillReceipts.exe`.

The app is not signed, so Windows may say "Windows protected your PC". Choose **More info**, then **Run anyway**. To check first that your file was built by GitHub from this repository's code:

```sh
gh attestation verify SkillReceipts-Setup.exe --repo joeyhlu/skill-receipts
```

It works offline with the catalog it came with. **Update catalog** in the app gets the newest one.

Nothing to install? Use the [site](https://joeyhlu.github.io/skill-receipts/).

New in 1.0.1:

- Getting the newest catalog no longer fails when Windows is still reading the old one.
- A scan from your computer keeps every search result. If it is cut short, the next one goes on from there.
