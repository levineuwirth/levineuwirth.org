---
title: Licenses and third-party notices
description: The scope of the site's code and prose licenses, public-domain credits, and third-party notices.
---

## Code and original prose

Levi Neuwirth's website code and its software documentation are licensed
under the [GNU General Public License, version 2 or any later version](/licenses/GPL-2.0-or-later.txt),
with an additional permission that leaves the websites it generates outside
that license. This includes the generator, scripts, stylesheets, templates,
tests, and build and server configuration. The engine's own notice is at
[/licenses/Ozymandias.txt](/licenses/Ozymandias.txt). Versions through commit
`0ff8792` were released under the [MIT license](/licenses/MIT-through-0ff8792.txt),
which still applies to copies of them.

Levi Neuwirth's original prose and textual content data are licensed under
[CC BY-NC-SA 4.0](/licenses/CC-BY-NC-SA-4.0.txt), unless a more specific
notice says otherwise. Attribute Levi Neuwirth and link to the original
page when sharing. The linked legal text sets out the terms, including
attribution, non-commercial use and sharing adaptations under the same
license. This covers essays, blog posts, page text, and authored text in
content and CV data, but not the pages that present musical compositions
(below); facts and bibliographic records
are covered only to the extent that the author holds applicable rights.

These grants exclude third-party material and public-domain works. They do
not automatically cover photographs, illustrations, scores, recordings or
paper PDFs: consult the notice on the individual work. A page's prose
license does not relicense its embedded works, quotations or linked files.
Earlier grants and more specific notices on individual works remain in effect.

## Musical compositions

Levi Neuwirth's musical compositions, at [/music/](/music/), are
copyrighted and all rights are reserved: their scores, recordings and the
pages that present them, program notes included, are under no public
license. Each composition's
page says so in its rights notice. Ask the composer for permission to
perform, record, copy or arrange them.

## Public-domain works

- William Shakespeare, *Sonnet 60* (1609), at
  [/poetry/sonnet-60.html](/poetry/sonnet-60.html), and its excerpt on
  *Memento Mori*: public domain.
- Percy Bysshe Shelley, *Ozymandias* (1818), at
  [/poetry/ozymandias.html](/poetry/ozymandias.html): public domain.
- Rainer Maria Rilke, *Duineser Elegien* (1923), at
  [/poetry/duino-elegies/](/poetry/duino-elegies/), in the German of the
  first edition: public domain.
- W. B. Yeats, *The Song of the Happy Shepherd* (1889), at
  [/poetry/song-of-the-happy-shepherd.html](/poetry/song-of-the-happy-shepherd.html):
  public domain.
- Robert Herrick, *To the Virgins, to Make Much of Time* (1648), at
  [/poetry/to-the-virgins.html](/poetry/to-the-virgins.html): public domain.
- Gustave Doré, *Paradiso*, Canto 31, the engraving reproduced as
  [/images/canto31.jpg](/images/canto31.jpg) on *Memento Mori*: public domain.

The [Public Domain Mark](https://creativecommons.org/publicdomain/mark/1.0/)
identifies the status of these works; it is not a new license grant.

## Archived material

The archive preserves works by their original authors. The site's GPL and
CC BY-NC-SA licenses do not apply to the preserved works or their extracted
text. Each wrapper links to the original and records the capture's provenance.

- Daniel J. Bernstein, [*Cycle counts for AES*](https://cr.yp.to/aes-speed.html),
  preserved in `archive/djb-aes-speed/`. No additional reuse license is
  granted by this site. Consult the original author's terms.
- NIST, [*FIPS 203: Module-Lattice-Based Key-Encapsulation Mechanism Standard*](https://doi.org/10.6028/NIST.FIPS.203),
  preserved in `archive/nist-fips-203/`. The document retains its own notices.
- Henry E. Brady and Thomas B. Kent, [*Fifty Years of Declining Confidence
  & Increasing Polarization in Trust in American Institutions*](https://doi.org/10.1162/daed_a_01943),
  *Dædalus* 151(4), 2022, © 2022 by Henry E. Brady & Thomas B. Kent,
  preserved unmodified in `archive/brady-kent-trust-american-institutions/`.
  Published by its authors under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/),
  which governs its reuse; this site adds no terms of its own.

Other attributed excerpts retain their source's rights and terms.

## Code-reference snapshots

Snapshots under `code-refs/` keep the license of the upstream repository
at the recorded commit. They are excluded from this site's blanket grants.

- James Petrie's [VerInf](https://github.com/JamesPetrie/VerInf), copyright
  2026 James Petrie: the [full upstream MIT notice](/licenses/VerInf-MIT.txt)
  is retained for snapshots under `code-refs/github/JamesPetrie/VerInf/`.
  It matches the notice at ten of the eleven stored commits. The earlier
  `2bdf823b08ea012cf5d26eeaac1c65698bb51e20` snapshot predates that file;
  consult the upstream author for its reuse terms. This site grants no
  additional rights in it.

## Fonts

The following font software is distributed under the SIL Open Font License
1.1. The complete copyright notices and OFL terms accompany the served fonts:

- Spectral, the Spectral Project Authors: [OFL-Spectral.txt](/fonts/OFL-Spectral.txt).
- Fira Sans, the Mozilla Foundation, Telefonica S.A., bBox Type GmbH and
  Carrois Corporate GbR: [OFL-FiraSans.txt](/fonts/OFL-FiraSans.txt).
  The notice retains the reserved name “Fira”, so the modified subsets are
  named “LN Sans” in their own name tables; the stylesheets still call the
  family “Fira Sans”.
- IBM Plex Mono, IBM Corp.: [OFL-IBMPlexMono.txt](/fonts/OFL-IBMPlexMono.txt).
  The notice retains the reserved name “Plex”, so the modified subsets are
  named “LN Mono” in their own name tables; the stylesheets still call the
  family “IBM Plex Mono”.
- Latin Modern Math 1.959, B. Jackowski, P. Strzelczyk and P. Pianowski for
  the TeX users groups: the GUST Font License, a form of the LaTeX Project
  Public License 1.3c ([GUST-FONT-LICENSE-LatinModernMath.txt](/fonts/GUST-FONT-LICENSE-LatinModernMath.txt)).
  Cut down to the characters the site's maths uses, and so, as the license
  asks of a modified font, named “LN Math” in its own name tables; the
  stylesheets still call it “Latin Modern Math”.
- Tempo Notes is a modified font containing glyphs from MuseScore's Leland
  Text, renamed for this site: [OFL-Leland.txt](/fonts/OFL-Leland.txt).
  The upstream notice retains the reserved name “Leland”.

Spectral, Fira Sans and IBM Plex Mono are subset for web delivery by
`tools/subset-fonts.py`, which keeps each font's copyright, license and URL
records. These font files remain under the OFL, independently of the
documents using them.

## Browser libraries and model

- [Leaflet 1.9.4](https://github.com/Leaflet/Leaflet/tree/v1.9.4): BSD 2-Clause,
  copyright 2010–2023 Volodymyr Agafonkin and 2010–2011 CloudMade.
  [Full notice](/licenses/Leaflet-BSD-2-Clause.txt).
- [Leaflet.markercluster 1.5.3](https://github.com/Leaflet/Leaflet.markercluster/tree/v1.5.3):
  MIT, copyright 2012 David Leaver. [Full notice](/licenses/Leaflet.markercluster-MIT.txt).
- [Prism 1.29.0](https://github.com/PrismJS/prism/tree/v1.29.0), with its
  Rust and diff components: MIT, copyright 2012 Lea Verou.
  [Full notice](/licenses/PrismJS-MIT.txt). Highlights code on pages that show it.
- Mozilla PDF.js retains its distributed [Apache 2.0 license and notices](/pdfjs/LICENSE)
  and the notices in its release bundle.
- The semantic-search model, [Xenova/all-MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2),
  retains its upstream [Apache 2.0 terms](/licenses/Apache-2.0.txt).
- [transformers.js 2.17.2](https://github.com/xenova/transformers.js/tree/2.17.2):
  Apache 2.0, the Hugging Face transformers.js authors.
  [Full license](/licenses/Apache-2.0.txt). Self-hosted under `/transformers/`
  with the WebAssembly builds of the ONNX Runtime 1.14.0 it carries.
- [ONNX Runtime](https://github.com/microsoft/onnxruntime/tree/v1.14.0): MIT,
  copyright Microsoft Corporation. [Full notice](/licenses/onnxruntime-MIT.txt).
- [Vega 5.33.1](https://github.com/vega/vega/tree/v5.33.1),
  [Vega-Lite 5.23.0](https://github.com/vega/vega-lite/tree/v5.23.0),
  [Vega-Embed 6.29.0](https://github.com/vega/vega-embed/tree/v6.29.0) and
  [vega-interpreter 1.2.1](https://www.npmjs.com/package/vega-interpreter/v/1.2.1)
  (part of Vega, under its license):
  BSD 3-Clause, copyright 2015–2023 University of Washington Interactive
  Data Lab. [Full notice](/licenses/Vega-BSD-3-Clause.txt). Self-hosted under
  `/vega/`, for pages with interactive figures.

## Build tools

The vendored `tools/bin/monolith` is the GNU/Linux x86-64 executable from
[monolith 2.10.1](https://github.com/Y2Z/monolith/releases/tag/v2.10.1),
SHA-256 `663ca914b078e91d5a854b4a07e913c613bbbcfe8fb11a24da1a6ab23c9205df`.
Monolith's own code is dedicated under [CC0 1.0](/licenses/monolith-CC0.txt).
Its dependencies retain their individual licenses; CC0 does not replace
those notices. The [dependency notice bundle](/licenses/monolith-dependencies.txt)
covers the pinned Linux CLI dependency tree, including vendored OpenSSL,
and provides each package's version, source URL and checksum.

Installed build dependencies are governed by their own package licenses.
