# Contributing

Thanks for your interest in improving this project! 🎉 It is a community
reverse-engineering effort for **EseeCloud / JUAN** Wi-Fi battery cameras, and
help with other camera models, captures and fixes is very welcome.

*(Version française plus bas.)*

## Ways to help

- **Report a model that works (or doesn't).** Open an issue with your camera model,
  firmware version and which features worked.
- **Submit a protocol capture.** The single most useful contribution: a PCAPdroid
  capture of a live session / wake-up for a model we don't cover yet. Everything is
  plaintext on the wire, so a capture usually unlocks a new model quickly.
  ⚠️ **Scrub personal data** before sharing (EseeID, login hash, account e-mail,
  local IPs, MAC). Prefer sharing only the relevant frames.
- **Code.** Bug fixes, new entities (SD playback, two-way audio), better wake-up
  reliability, HA best-practices.

## Dev guidelines

- **No new runtime dependencies.** The code is deliberately **standard-library only**
  (both the integration and the go2rtc bridge). Keep it that way unless there is a
  very strong reason.
- **Keep secrets out of the repo.** Never commit real EseeIDs, login hashes, IP
  addresses, tokens or account credentials. Use placeholders (`<ESEEID>`, `<HASH>`).
- **Scope.** Interoperability with hardware the user owns, for local use only. No
  code whose purpose is to bypass or disable a protection.
- **Style.** Follow the existing style; keep functions small and documented. Python
  3.11+ (matches recent Home Assistant).

## Testing a change

1. **go2rtc bridge:** run `python3 stream.py <ESEEID> --hash <HASH> --stream 1 > out.h265`
   and check with `ffprobe out.h265` (expect `hevc`).
2. **Integration:** copy `custom_components/eseecloud/` into HA `config/custom_components/`,
   restart, add the integration, and verify the entities. You can sanity-check imports
   against your HA version with:
   `python3 -c "import custom_components.eseecloud.config_flow"` (with `/config` on the path).

## Pull requests

- One logical change per PR, with a clear description.
- Say which model(s) / HA version you tested on.
- Make sure `python3 -m py_compile` passes on the files you touched.

---

## Contribuer (FR)

- **Signale un modèle** (qui marche ou pas) via une issue : modèle, firmware, features OK.
- **Partage une capture** PCAPdroid d'une session live / d'un réveil pour un modèle non
  couvert — c'est la contribution la plus utile (tout est en clair). **Anonymise**
  d'abord (EseeID, hash, e-mail, IP, MAC).
- **Code** : corrections, nouvelles entités (lecture SD, audio bidirectionnel), fiabilité
  du réveil.

Règles : **aucune dépendance** (stdlib only), **aucun secret** dans le dépôt
(placeholders `<ESEEID>` / `<HASH>`), usage **local** sur du matériel possédé, aucune
protection contournée.

Merci ! 🙏
