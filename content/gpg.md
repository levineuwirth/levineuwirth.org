---
title: GPG Key
description: >-
  Post-quantum OpenPGP key, fingerprint, and verification steps for
  ln@levineuwirth.org.
history:
  - date: "2026-12-03"
  - date: "2026-03-25"
  - date: "2026-03-17"

---

Public key for [ln@levineuwirth.org](mailto:ln@levineuwirth.org). It is a post-quantum OpenPGP key: ML-DSA-87+Ed448 for signatures and ML-KEM-1024+X448 for encryption. It also signs every page of this site.

**Fingerprint:**
```
2871 3624 F030 FCB2 97B6 F02D C465 9612
DBA8 F911 A4A1 6CE7 F067 BCF5 C9B1 2551
```

Download: [pubkey.asc](/gpg/pubkey.asc)

## Verification

This is a version 6 key (RFC 9580) with post-quantum algorithms, which GnuPG 2.4 cannot import. Use [Sequoia](https://sequoia-pgp.org/)'s `sq` 1.5 or newer, built with its OpenSSL backend:

```bash
curl -sO https://levineuwirth.org/gpg/pubkey.asc
sq inspect pubkey.asc
```

To check a page against its signature:

```bash
curl -sO https://levineuwirth.org/index.html
curl -sO https://levineuwirth.org/index.html.sig
sq verify --signer-file pubkey.asc --signature-file index.html.sig index.html
```

**Previous key (superseded 2026-12-03):** `CD90 AE96 383B BAF4 15A1  D740 B01A 01AD 1B5C 9663` (Ed25519). It has been replaced by the post-quantum key above and will be retired. Use the new key where your software supports it.

For why now, see [this advisory on the move to post-quantum cryptography](https://media.defense.gov/2026/Dec/01/2004039413/-1/-1/0/CSA_Immediate_Actions_Push_Toward_PQC.PDF).
