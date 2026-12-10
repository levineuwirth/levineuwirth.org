---
title: Search
search: true
description: >-
  Search this site by keyword or by meaning. Both indexes are built at
  compile time and queried in your browser.
# Pure-navigation page: keep the search interface itself out of the
# keyword index (templates/page.html reads this).
search-exclude: true
# Nor in search engines: a results page is not a destination. The sitemap
# already leaves it out, with every other undated standalone page.
noindex: true
history:
  - date: "2026-06-19"
  - date: "2026-04-12"
  - date: "2026-03-23"
  - date: "2026-03-19"
  - date: "2026-03-17"

---

<!-- Tab buttons must stay unindented: Pandoc parses indented lines inside a
     raw <div> as Markdown and wraps them in a <p>, which would break the
     tablist → tab ownership the ARIA tabs pattern requires.
     The Filters toggle shares the tab row because the filters apply to
     both tabs; it sits outside the tablist, which may own only tabs. -->
<div class="search-bar">
<div class="search-tabs" role="tablist" aria-label="Search mode">
<button type="button" id="search-tab-keyword" class="search-tab is-active" data-tab="keyword" role="tab" aria-selected="true" aria-controls="search" tabindex="0">Keyword</button>
<button type="button" id="search-tab-semantic" class="search-tab" data-tab="semantic" role="tab" aria-selected="false" aria-controls="search-panel-semantic" tabindex="-1">Semantic</button>
</div>
<button type="button" class="library-filter-toggle" aria-expanded="false" aria-controls="search-filters">
Filters<span class="filter-toggle-badge"></span>
</button>
</div>

<noscript>
<p class="search-noscript"><strong>Search needs JavaScript.</strong> Both the
keyword index and the semantic index are built and queried in your browser, so
neither tab above will respond with scripting turned off. Browse directly
instead: <a href="/library.html">Library</a> (everything, filterable),
<a href="/new.html">New</a> (most recent first),
<a href="/current.html">Current</a>, <a href="/me.html">Me</a>,
<a href="/work.html">Work</a>, or the portals —
<a href="/research/">Research</a>, <a href="/fiction/">Fiction</a>,
<a href="/poetry/">Poetry</a>, <a href="/music/">Music</a>,
<a href="/photography/">Photography</a>, <a href="/ai/">AI</a>,
<a href="/tech/">Tech</a>, <a href="/mathematics/">Mathematics</a>,
<a href="/epistemology/">Epistemology</a>, <a href="/philosophy/">Philosophy</a>,
<a href="/sociology/">Sociology</a>, <a href="/education/">Education</a>,
<a href="/meta/">Meta</a>. The filter controls below are also inert without
scripting.</p>
</noscript>

<div id="search-filters" class="library-filters" hidden>
<div class="filter-row">
<span class="filter-label" data-ep-term="status">status</span>
<div class="filter-options">
<button type="button" class="filter-btn filter-status-btn" data-value="draft">draft</button>
<button type="button" class="filter-btn filter-status-btn" data-value="working model">working model</button>
<button type="button" class="filter-btn filter-status-btn" data-value="durable">durable</button>
<button type="button" class="filter-btn filter-status-btn" data-value="refined">refined</button>
<button type="button" class="filter-btn filter-status-btn" data-value="superseded">superseded</button>
<button type="button" class="filter-btn filter-status-btn" data-value="deprecated">deprecated</button>
</div>
</div>
<div class="filter-row">
<span class="filter-label" data-ep-term="confidence">confidence</span>
<div class="filter-options">
<span class="filter-prefix">&ge;</span>
<input type="number" id="filter-confidence" class="filter-number" min="0" max="100" placeholder="&mdash;" aria-label="Minimum confidence" />
</div>
</div>
<div class="filter-row">
<span class="filter-label" data-ep-term="importance">importance</span>
<div class="filter-options">
<span class="filter-prefix">&ge;</span>
<button type="button" class="filter-btn filter-threshold-btn" data-field="importance" data-value="1">1</button>
<button type="button" class="filter-btn filter-threshold-btn" data-field="importance" data-value="2">2</button>
<button type="button" class="filter-btn filter-threshold-btn" data-field="importance" data-value="3">3</button>
<button type="button" class="filter-btn filter-threshold-btn" data-field="importance" data-value="4">4</button>
<button type="button" class="filter-btn filter-threshold-btn" data-field="importance" data-value="5">5</button>
</div>
</div>
<div class="filter-row">
<span class="filter-label" data-ep-term="evidence">evidence</span>
<div class="filter-options">
<span class="filter-prefix">&ge;</span>
<button type="button" class="filter-btn filter-threshold-btn" data-field="evidence" data-value="1">1</button>
<button type="button" class="filter-btn filter-threshold-btn" data-field="evidence" data-value="2">2</button>
<button type="button" class="filter-btn filter-threshold-btn" data-field="evidence" data-value="3">3</button>
<button type="button" class="filter-btn filter-threshold-btn" data-field="evidence" data-value="4">4</button>
<button type="button" class="filter-btn filter-threshold-btn" data-field="evidence" data-value="5">5</button>
</div>
</div>
<div class="filter-row">
<span class="filter-label" data-ep-term="trust">trust</span>
<div class="filter-options">
<span class="filter-prefix">&ge;</span>
<input type="number" id="filter-score" class="filter-number" min="0" max="100" placeholder="&mdash;" aria-label="Minimum trust score" />
</div>
</div>
<div class="filter-row">
<span class="filter-label" data-ep-term="scope">scope</span>
<div class="filter-options">
<span class="filter-prefix">&ge;</span>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="scope" data-index="0">personal</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="scope" data-index="1">local</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="scope" data-index="2">average</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="scope" data-index="3">broad</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="scope" data-index="4">civilizational</button>
</div>
</div>
<div class="filter-row">
<span class="filter-label" data-ep-term="novelty">novelty</span>
<div class="filter-options">
<span class="filter-prefix">&ge;</span>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="novelty" data-index="0">conventional</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="novelty" data-index="1">moderate</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="novelty" data-index="2">idiosyncratic</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="novelty" data-index="3">innovative</button>
</div>
</div>
<div class="filter-row">
<span class="filter-label" data-ep-term="practicality">practicality</span>
<div class="filter-options">
<span class="filter-prefix">&ge;</span>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="practicality" data-index="0">abstract</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="practicality" data-index="1">low</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="practicality" data-index="2">moderate</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="practicality" data-index="3">high</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="practicality" data-index="4">exceptional</button>
</div>
</div>
<div class="filter-row">
<span class="filter-label" data-ep-term="stability">stability</span>
<div class="filter-options">
<span class="filter-prefix">&ge;</span>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="stability" data-index="0">volatile</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="stability" data-index="1">revising</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="stability" data-index="2">fairly stable</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="stability" data-index="3">stable</button>
<button type="button" class="filter-btn filter-ordinal-btn" data-field="stability" data-index="4">established</button>
</div>
</div>
<div class="filter-row">
<span class="filter-label">archive</span>
<div class="filter-options">
<button type="button" class="filter-btn filter-archive-mode-btn" data-value="exclude" title="Hide archived-copy pages from results">exclude</button>
<button type="button" class="filter-btn filter-archive-mode-btn" data-value="only" title="Show only archived-copy pages">only</button>
</div>
</div>
<div class="filter-row">
<span class="filter-label">link status</span>
<div class="filter-options">
<button type="button" class="filter-btn filter-archive-status-btn" data-value="live">live</button>
<button type="button" class="filter-btn filter-archive-status-btn" data-value="moved">moved</button>
<button type="button" class="filter-btn filter-archive-status-btn" data-value="rotted">rotted</button>
<button type="button" class="filter-btn filter-archive-status-btn" data-value="error">error</button>
</div>
</div>
<p class="filter-note">Pages that carry no epistemic metadata — the vita, indexes, utility pages — are never removed by the status, confidence, importance, evidence, trust, scope, novelty, practicality, or stability filters. Those filters narrow the classified material only; the archive and link-status filters apply to every result.</p>
<div class="filter-row filter-row-actions">
<button type="button" class="filter-clear-btn">Clear all</button>
</div>
</div>

<div id="search" class="search-panel is-active" data-panel="keyword" role="tabpanel" aria-labelledby="search-tab-keyword"></div>
<!-- A <div>, not a <p>: the first <p> child of #markdownBody takes the
     site-wide drop cap, which turned "0 ms" into a giant numeral. -->
<div id="search-timing" aria-live="polite"></div>

<div id="search-panel-semantic" class="search-panel" data-panel="semantic" role="tabpanel" aria-labelledby="search-tab-semantic" hidden>
<input id="semantic-query" class="semantic-query-input" type="search" placeholder="Describe what you're looking for…" aria-label="Semantic search query" autocomplete="off" spellcheck="false">
<p id="semantic-status" class="semantic-status" aria-live="polite"></p>
<div id="semantic-results"></div>
</div>
