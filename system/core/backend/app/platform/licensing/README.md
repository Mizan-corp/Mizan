# licensing

Workspace licences for on-site installs: `services/licences.py`; licence keys (Ed25519 signing and checks): `keys.py`.

Every licence is an Ed25519 key. The older check that verified keys signed with `SECRET_KEY` itself
(`services/licensing.py` and the public `POST /platform/verify-license`) was removed (SYSTEM-REVIEW R17,
after keys per purpose): nothing issued or read those keys.
