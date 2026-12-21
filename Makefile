# This site's make targets: the engine's (engine/engine.mk: the build and
# its steps, the tests, the reports) and its own, the CV PDFs and the deploy.

.PHONY: pdfs deploy deploy-locked deploy-guard deploy-preflight deploy-engine-check deploy-engine-built deploy-push deploy-push-engine deploy-push-site deploy-recheck deploy-rsync-inplace deploy-rsync-inplace-locked deploy-rsync-atomic deploy-rsync-atomic-locked deploy-target-check deploy-clean

# Source .env for the deploy target if it exists.
# .env format: KEY=value (one per line, no `export` prefix, no quotes needed).
# Only the variables explicitly listed below are exported to recipe
# subprocesses — bare `export` would leak every .env key (including any
# future GITHUB_TOKEN) into every child process.
-include .env
export VPS_USER VPS_HOST VPS_PATH

# What this site's build reads beyond the engine's BUILD_INPUTS: the CV
# sources, the served nginx configuration, and the documents published
# verbatim under /source/.
SITE_INPUTS := yaml-source nginx LICENSE LICENSE-CONTENT THIRD-PARTY.md README.md WRITING.md PHOTOGRAPHY.md
# The CV and résumé variant resolver's own suite.
SITE_TEST_DIRS := yaml-source

# The engine: Ozymandias, checked out beside this site as ../ozymandias and
# linked here as engine, which Git ignores; the link is made on first use.
# Until the engine leaves this repository (A10b) engine/ is a directory.
ifeq ($(wildcard engine/engine.mk),)
# A directory, or a link to one, that is no engine is left for you to look
# at; a link to nothing is made again.
ifneq ($(shell [ -e engine ] && echo here),)
$(error engine holds no engine.mk: it should be a checkout of Ozymandias, or a link to one)
endif
ifeq ($(wildcard ../ozymandias/engine.mk),)
$(error No engine: clone Ozymandias beside this site, as ../ozymandias (git clone https://git.levineuwirth.org/neuwirth/ozymandias ../ozymandias); make then links it as engine)
endif
$(shell ln -sfn ../ozymandias engine)
endif
include engine/engine.mk

# The Coffee Compendium's pages (content/coffee/, static/coffee/map.json,
# both ignored by Git) are written from data/coffee.yaml before every build,
# the deploy's included: tools/coffee.py writes only what changed, so an
# unchanged record rebuilds nothing, and a record it cannot read stops the
# build before it starts. COFFEE_DATA=<file> builds them from another record
# (a trial run), never published by a deploy, which refuses it.
.PHONY: coffee
coffee:
	@python3 tools/coffee.py write $(if $(COFFEE_DATA),--data $(COFFEE_DATA))
build-locked dev-locked watch-locked: coffee

# Rebuild the CV + website résumé from yaml-source/ and refresh static/.
# Standalone helper — NOT a dependency of `build` or `deploy`. Run manually
# after editing a YAML under yaml-source/data/; check-site warns when the
# PDFs are older than their sources (tools/cv-pdfs.py, audit C02). The site build copies
# static/*.pdf through unchanged, so a subsequent `make build` picks them up.
#
# The ATS variant (yaml-source/output/resume_ats.pdf) is intentionally not
# copied to static/ — it's a submission artifact, not a website asset. To
# regenerate it too, run `make -C yaml-source ats` directly.
#
# yaml-source/ IS tracked — its data/, templates/ and build.py are in Git,
# and build/Vita.hs reads yaml-source/data/*.yml to render the Vita page, so
# a fresh clone has the sources. Only the artifacts are ignored
# (yaml-source/build/, yaml-source/output/, yaml-source/variants/private/).
# What a fresh clone can lack is the LaTeX toolchain, and the guard below
# is really about `make -C yaml-source all` needing xelatex. (C08)
pdfs:
	@if [ ! -d yaml-source ]; then \
	  echo "pdfs: yaml-source/ not present — skipping"; \
	  exit 0; \
	fi
# yaml-source/build.py needs Jinja2, which the site's venv has and a system
# Python may not: the venv's bin/ goes first when there is one.
	@PATH="$(abspath $(dir $(VENV_PY))):$$PATH" $(MAKE) -C yaml-source all
	@cp yaml-source/output/cv.pdf static/cv.pdf
	@cp yaml-source/output/resume.pdf static/resume.pdf
	@python3 tools/cv-pdfs.py write
# Their thumbnails are tracked too, and the deploy's build remakes them: made
# here, they go into the same commit, where a deploy after `make pdfs` found
# them changed by its own build and refused at its recheck (audit 2026-12-08,
# X7).
	@$(MAKE) -s pdf-thumbs
	@echo "pdfs: static/cv.pdf, static/resume.pdf and their thumbnails refreshed; commit them with yaml-source/pdfs.sha256."

# ---------------------------------------------------------------------------
# deploy
# ---------------------------------------------------------------------------
# Every source input that is not content/ — the engine, templates/,
# static/, data/, yaml-source/, tools/, nginx/, the Makefile: BUILD_INPUTS
# in engine/engine.mk, with SITE_INPUTS above — was compiled into the
# site whether or not it was committed, and then
# `git push` advertised a source revision that does not describe the site
# that was just published. The signatures on those pages assert
# provenance, so they were asserting it about a revision nobody can fetch.
#
# deploy-preflight refuses that. It runs BEFORE the build so a dirty tree
# costs a second, not a full compile. (B05)
#
# code-refs/ and archive/ are written by the build itself (Stage 0 fetches
# snapshots for newly linked code and pages) and both are published, so
# deploy-preflight runs those fetchers first: a new snapshot then shows up
# here as an untracked input, in seconds, instead of shipping uncommitted
# (it did on 2026-10-01, audit X1).

# The build inputs under $(1) that differ from HEAD, one per line: tracked
# modifications, plus untracked files everywhere but data/ (see below).
dirty_inputs = { git status --porcelain --untracked-files=no -- $(1); \
	  git status --porcelain --untracked-files=normal -- $(filter-out data,$(1)) | grep '^??'; } | grep . || true

# deploy-preflight checks the tree before the build; deploy-recheck checks it
# again just before the push, because the build runs for minutes and reads
# its inputs as it goes — it compiles the generator twice (Stages 1 and 3)
# and validate discovers tests/ afresh. On 2026-10-01 a build/ edit made in
# that window was compiled into a published site that the pushed commit did
# not contain. content/ and tests/ are checked here too: the build's
# snapshot committed content/ before it started, so any change there since
# is also one the push would not carry.
RECHECK_PATHS := $(BUILD_INPUTS) content tests

# deploy-preflight's own: tests/ too, which validate runs, and content/ when
# SKIP_SNAPSHOT=1 leaves it uncommitted. Both passed the preflight and were
# refused at the recheck, after the whole build (audit 2026-12-08, D06).
PREFLIGHT_PATHS = $(BUILD_INPUTS) tests $(if $(filter 1,$(SKIP_SNAPSHOT)),content)

deploy-preflight:
	@if [ -n "$(COFFEE_DATA)" ]; then \
	   echo "deploy: COFFEE_DATA is set: the compendium would be published from $(COFFEE_DATA), not data/coffee.yaml. Refusing." >&2; \
	   exit 1; \
	 fi
	@branch=$$(git rev-parse --abbrev-ref HEAD); \
	 if [ "$$branch" != "main" ]; then \
	   echo "deploy: on branch '$$branch', not main — refusing." >&2; \
	   echo "        'git push -u origin main' below would push this branch's" >&2; \
	   echo "        commits to main while the site is built from it." >&2; \
	   exit 1; \
	 fi
# Fetch what the build would fetch before judging the tree, so that a
# snapshot for a newly linked page or code file is caught below.
	@python3 $(call tool,code-refs.py) fetch
	@if [ -x $(VENV_PY) ]; then $(VENV_PY) $(call tool,archive.py) fetch; fi
# Tracked modifications anywhere in BUILD_INPUTS, plus untracked files in
# all of them except data/. data/ is excluded from the untracked check
# on purpose: it is where every build artifact and state file lands
# (semantic-index.bin, similar-links.json, the freshness stamps), all
# gitignored or generated, and none of it is a source input a reader
# could be missing.
	@mkdir -p data; \
	 dirty=$$($(call dirty_inputs,$(PREFLIGHT_PATHS))); \
	 if [ -n "$$dirty" ]; then \
	   if [ "$(ALLOW_DIRTY_DEPLOY)" = "1" ]; then \
	     echo "deploy: ALLOW_DIRTY_DEPLOY=1 — publishing a tree that differs from HEAD:"; \
	     printf '%s\n' "$$dirty" | sed 's/^/    /'; \
	     { echo "# Uncommitted build inputs at deploy time"; \
	       echo "# date: $$(date -u +%Y-%m-%dT%H:%M:%SZ)"; \
	       echo "# HEAD: $$(git rev-parse HEAD)"; \
	       printf '%s\n' "$$dirty"; } > data/last-deploy-dirty.txt; \
	     echo "deploy: recorded in data/last-deploy-dirty.txt (local only — never shipped)"; \
	   else \
	     echo "deploy: uncommitted build inputs — the pushed revision would not" >&2; \
	     echo "        describe the site being published. Refusing." >&2; \
	     printf '%s\n' "$$dirty" | sed 's/^/    /' >&2; \
	     echo "" >&2; \
	     echo "        Commit them, or re-run with ALLOW_DIRTY_DEPLOY=1 to publish" >&2; \
	     echo "        anyway and record the list in data/last-deploy-dirty.txt." >&2; \
	     exit 1; \
	   fi; \
	 else \
	   rm -f data/last-deploy-dirty.txt; \
	   echo "deploy: build inputs are clean at $$(git rev-parse --short HEAD)"; \
	 fi
	@$(MAKE) --no-print-directory deploy-engine-check
# Score pages are ignored by git: a fresh checkout builds without them,
# but deploying it would remove the published scores.
	@$(PY) $(call tool,music-import.py) check
# The CV PDFs are built by hand (`make pdfs`): built from older CV data than
# yaml-source/ holds, they would publish a CV the Vita page contradicts.
# check-site only warns; here, before the build, it refuses (audit
# 2026-12-08, X7).
	@python3 tools/cv-pdfs.py check

# The engine, once it is a repository of its own (A10b): the site's status
# no longer sees it, so its own uncommitted changes refuse the deploy the
# same way, and since this deploy pushes the engine's main (the author,
# 2026-11-08), the engine must be on it. Inside the site it is the site's.
deploy-engine-check:
	@if $(engine_separate); then \
	   branch=$$(git -C engine symbolic-ref -q --short HEAD || echo "a detached HEAD"); \
	   if [ "$$branch" != "main" ]; then \
	     echo "deploy: the engine is on $$branch, not main — refusing: the deploy pushes the engine's main." >&2; \
	     exit 1; \
	   fi; \
	   dirty=$$($(engine_dirty)); \
	   if [ -z "$$dirty" ]; then \
	     echo "deploy: the engine is clean at $$(git -C engine rev-parse --short HEAD)"; \
	   elif [ "$(ALLOW_DIRTY_DEPLOY)" = "1" ]; then \
	     echo "deploy: ALLOW_DIRTY_DEPLOY=1 — publishing an engine that differs from its HEAD:"; \
	     printf '%s\n' "$$dirty" | sed 's/^/    /'; \
	     mkdir -p data; \
	     { echo "# engine HEAD: $$(git -C engine rev-parse HEAD)"; printf '%s\n' "$$dirty"; } >> data/last-deploy-dirty.txt; \
	   else \
	     echo "deploy: the engine has uncommitted changes — the pushed engine would not" >&2; \
	     echo "        describe the site being published. Refusing." >&2; \
	     printf '%s\n' "$$dirty" | sed 's/^/    /' >&2; \
	     exit 1; \
	   fi; \
	 fi

# The engine the site was built from (tools/build-freshness.sh records it),
# against the engine about to be pushed: the same commit, and committed.
deploy-engine-built:
	@test -f data/last-build-engine.txt || { echo "deploy: no data/last-build-engine.txt — run 'make build' first" >&2; exit 1; }
	@built=$$(sed -n 1p data/last-build-engine.txt); head=$$(git -C engine rev-parse HEAD); \
	 if [ "$$built" != "$$head" ]; then \
	   echo "deploy: the engine's HEAD ($$(echo $$head | cut -c1-12)) is not the commit the site was built from ($$(echo $$built | cut -c1-12)). Re-run 'make deploy'." >&2; \
	   exit 1; \
	 fi; \
	 if grep -qx dirty data/last-build-engine.txt && [ "$(ALLOW_DIRTY_DEPLOY)" != "1" ]; then \
	   echo "deploy: the site was built from an engine with uncommitted changes (ENGINE_DEV=1)." >&2; \
	   echo "        Commit them and re-run 'make deploy', or set ALLOW_DIRTY_DEPLOY=1." >&2; \
	   exit 1; \
	 fi

# Push the engine's main before the site's, once it is a repository of its
# own: the site says which engine it was built from, and that engine must be
# one anyone can fetch. A site that doesn't push its engine runs engine.mk's
# engine-published instead.
deploy-push-engine:
	@if $(engine_separate); then \
	   git -C engine push origin main || { echo "deploy: the engine's push failed — nothing of the site was pushed or published." >&2; exit 1; }; \
	   if [ "$$(git -C engine rev-parse HEAD)" != "$$(git -C engine rev-parse origin/main)" ]; then \
	     echo "deploy: the engine's origin/main is not its HEAD after the push — nothing of the site was pushed or published." >&2; \
	     exit 1; \
	   fi; \
	 fi

deploy-recheck:
	@python3 $(call tool,build-provenance.py) check
	@dirty=$$({ $(call dirty_inputs,$(RECHECK_PATHS)); if $(engine_separate); then $(engine_dirty); fi; }); \
	 if [ -z "$$dirty" ]; then \
	   echo "deploy: build inputs still match $$(git rev-parse --short HEAD)"; \
	 elif [ "$(ALLOW_DIRTY_DEPLOY)" = "1" ]; then \
	   echo "deploy: ALLOW_DIRTY_DEPLOY=1 — inputs that differ from HEAD at push time:"; \
	   printf '%s\n' "$$dirty" | sed 's/^/    /'; \
	 else \
	   echo "deploy: build inputs changed while the build ran. The site was compiled" >&2; \
	   echo "        from a tree the push would not describe. Nothing was pushed or" >&2; \
	   echo "        published:" >&2; \
	   printf '%s\n' "$$dirty" | sed 's/^/    /' >&2; \
	   echo "" >&2; \
	   echo "        Commit or revert them, then re-run 'make deploy'." >&2; \
	   exit 1; \
	 fi

# The document root as the rsync targets use it: blanks stripped and one
# trailing slash removed, matching what tools/deploy-guard.sh accepts.
VPS_DOCROOT = $(patsubst %/,%,$(strip $(VPS_PATH)))

# Everything that must hold before anything is pushed or rsynced. The rsync
# targets depend on it too, so it holds when one is re-run by hand after a
# failed transfer (audit D04), and so that what they send to is what was
# checked: each sub-make reads .env afresh.
deploy-guard:
	@python3 $(call tool,build-provenance.py) check
	@test -n "$(strip $(VPS_USER))" || { echo "deploy: VPS_USER not set in .env" >&2; exit 1; }
	@test -n "$(strip $(VPS_HOST))" || { echo "deploy: VPS_HOST not set in .env" >&2; exit 1; }
	@$(call tool,deploy-guard.sh) docroot "$(VPS_PATH)" >/dev/null
# Refuse to deploy a manifestly broken build. _site/index.html must
# exist and be non-empty before we run rsync --delete on the VPS.
	@test -s _site/index.html || { echo "deploy: _site/index.html is missing or empty — refusing to rsync" >&2; exit 1; }
# Dev artifacts must never ship. `make build` purges _site/drafts, so
# this firing means _site was produced by something else (e.g. a raw
# `cabal run site -- build` after a watch session) — rebuild properly.
	@if [ -d _site/drafts ]; then \
	  echo "deploy: _site/drafts exists — dev drafts must not deploy; run 'make build' (or 'make deploy-clean')" >&2; \
	  exit 1; \
	fi

deploy:
	@$(WITH_LOCK) $(MAKE) --no-print-directory deploy-locked

# A deploy requires a WebP companion for every JPEG/PNG: without cwebp
# on the deploying machine, every photograph shipped at full JPEG weight
# until 2026-10-04 while each build only warned. Exported so the validate
# it runs, a sub-make, sees it. `make deploy REQUIRE_WEBP=` overrides it,
# knowingly.
deploy-locked: export REQUIRE_WEBP = 1
# The suites report a line of dots, not every test by name (engine.mk).
deploy-locked: export TEST_VERBOSE =
# ALLOW_DIRTY_DEPLOY=1 accepts a dirty engine at deploy-engine-check; the
# build's engine-committed asks for ENGINE_DEV=1, and refused it there (D06).
# A conditional, not one variable naming itself: that loops in GNU Make.
ifeq ($(ALLOW_DIRTY_DEPLOY),1)
deploy-locked: export ENGINE_DEV = 1
endif
deploy-locked: deploy-preflight build-locked validate sign
	@$(MAKE) --no-print-directory deploy-guard
# The revision that was actually compiled. tools/build-freshness.sh
# writes data/last-build-commit.txt from `git rev-parse HEAD` right
# after the last successful compile pass; if HEAD has moved since, the
# push below would advertise a commit the published HTML never saw.
	@test -f data/last-build-commit.txt || { echo "deploy: no data/last-build-commit.txt — run 'make build' first" >&2; exit 1; }
	@built=$$(cat data/last-build-commit.txt); head=$$(git rev-parse HEAD); \
	 if [ "$$built" != "$$head" ]; then \
	   echo "deploy: HEAD ($$(echo $$head | cut -c1-12)) is not the commit that was built ($$(echo $$built | cut -c1-12))." >&2; \
	   echo "        Something committed between the build and the deploy. Re-run 'make deploy'." >&2; \
	   exit 1; \
	 fi
	@$(MAKE) --no-print-directory deploy-engine-built
	@$(MAKE) --no-print-directory deploy-recheck
# The destination, before anything is pushed: a push the guard then refused
# left the repositories ahead of the live site (audit 2026-12-08, D04). The
# rsync targets run it again just before they send.
	@$(MAKE) --no-print-directory deploy-target-check
	@command -v notify-send >/dev/null 2>&1 && notify-send "make deploy" "Ready to push & rsync — waiting for auth" || true
# Push first: a successful push is cheap to roll back, while a
# half-completed rsync is harder to recover from. If the push
# fails (auth, branch protection, network), abort before touching
# the VPS so the public source repo and the live site stay in sync.
# The engine's main goes first, so the site never names an engine commit
# that isn't published.
	@$(MAKE) --no-print-directory deploy-push
	@if [ "$(ATOMIC_DEPLOY)" = "1" ]; then \
	  $(MAKE) --no-print-directory deploy-rsync-atomic-locked; \
	else \
	  $(MAKE) --no-print-directory deploy-rsync-inplace-locked; \
	fi

# Both pushes go to Forgejo, so the token is asked for once: they share a
# credential cache private to this deploy (tools/with-deploy-credentials.sh).
# The pushes are in sub-make targets of their own, as ordinary recipe lines:
# make runs a line that names $(MAKE) even under -n, so a push sharing one
# would run in `make -n deploy`. The engine's push is a prerequisite of the
# site's, not a goal beside it, so that even `make -k` never pushes the site
# after the engine's push has failed.
FORGEJO_URL := https://git.levineuwirth.org

deploy-push:
	@tools/with-deploy-credentials.sh "$(FORGEJO_URL)" $(MAKE) --no-print-directory deploy-push-site

deploy-push-site: deploy-push-engine
	git push -u origin main

# rsync reports its totals only; the file-by-file list (-v) ran to
# hundreds of lines. `make deploy RSYNC_INFO=-v` brings it back.
RSYNC_INFO ?= --info=stats1

# The default publication path: rsync straight into the live document root. Not
# atomic — for the ~30 seconds rsync runs, a visitor can get a page whose
# signature has not landed yet. The first-party JS and CSS of this build go first,
# and the pages only once all of it has arrived, so however far the transfer gets,
# no page on the server names a version that is not there.
#
# The dry run first refuses a destination that is not the live site (no
# index.html there) or a transfer that would delete more than
# DEPLOY_MAX_DELETE files — see tools/deploy-guard.sh for the overrides.
#
# Earlier versions of the first-party JS and CSS stay on the server for readers
# holding pages from before this deploy (tools/asset-versions.py, which also
# says what a deploy that fails leaves behind).
#
# Run by hand, after a failed transfer, it takes the build lock as the deploy
# does, so that no build or clean can change _site under it (audit
# 2026-12-08, D04).
deploy-rsync-inplace:
	@$(WITH_LOCK) $(MAKE) --no-print-directory deploy-rsync-inplace-locked

# What the transfer will be, refused when it is not to the live site or
# deletes too much (tools/deploy-guard.sh). For an atomic deploy the live
# site is the release the document root's link points at, and the new
# release is what it would become.
deploy-target-check: deploy-guard
	@python3 $(call tool,asset-versions.py) filter _site > data/deploy-filter.txt
	@$(call tool,deploy-guard.sh) target _site "$(strip $(VPS_USER))@$(strip $(VPS_HOST)):$(VPS_DOCROOT)/" data/deploy-filter.txt

deploy-rsync-inplace-locked: deploy-target-check
	@python3 $(call tool,asset-versions.py) attempt _site
	@python3 $(call tool,build-provenance.py) check
	@echo "deploy: sending this build's assets"
	@version=$$(python3 $(call tool,asset-versions.py) current _site) && [ -n "$$version" ] \
	   || { echo "deploy: _site names no asset version — nothing was sent" >&2; exit 1; }; \
	 rsync -azR $(RSYNC_INFO) "_site/./assets/$$version/" "$(strip $(VPS_USER))@$(strip $(VPS_HOST)):$(VPS_DOCROOT)/"
	@python3 $(call tool,build-provenance.py) check
	@echo "deploy: sending the site"
	@rsync -az $(RSYNC_INFO) --delete --filter="merge data/deploy-filter.txt" _site/ "$(strip $(VPS_USER))@$(strip $(VPS_HOST)):$(VPS_DOCROOT)/"
	@python3 $(call tool,asset-versions.py) deployed _site

# ---------------------------------------------------------------------------
# ATOMIC_DEPLOY=1 — opt-in release directories  (B06)
# ---------------------------------------------------------------------------
# Publishes into $(VPS_PATH).releases/<utc-timestamp>/ and then flips
# $(VPS_PATH) itself, which must be a SYMLINK, to point at it. The flip is a
# rename(2) over the old symlink, so every request is served entirely by one
# release or entirely by the next.
#
# ONE-TIME SERVER STEP (nothing here does it for you — it moves the live
# document root, so it is yours to run and verify):
#
#     ssh user@host
#     P=/srv/http/levineuwirth.org          # your VPS_PATH
#     mkdir -p "$P.releases"
#     mv "$P" "$P.releases/initial"
#     ln -s "$P.releases/initial" "$P"
#     ls -l "$P"                            # must show a symlink
#     sudo nginx -t && sudo systemctl reload nginx
#
# nginx follows the symlink with its default `disable_symlinks off`. If the
# vhost sets `disable_symlinks on`, point `root` at $(VPS_PATH).releases/current
# instead and skip the symlink-at-VPS_PATH arrangement.
#
# ATOMIC_KEEP (default 3) release directories are retained for rollback,
# the newest by their names (the release's UTC time), and never the one the
# document root points at. By modification time, the release just switched
# to could go: rsync -a gives it _site's own time, which may be older than
# the releases before it (audit 2026-12-08, D05, which saw it happen). Only
# directories named as releases are pruned; `initial`, from the one-time step,
# is left for you. A release that is not published (its transfer, the check
# after it, or the switch failed) is removed, unless it went live:
#
#     ssh user@host 'ln -sfn "$P.releases/<older>" "$P.tmp" && mv -Tf "$P.tmp" "$P"'
#
# --link-dest hard-links unchanged files against the previous release, so a
# retained release costs only what actually changed. Earlier versions of the
# first-party JS and CSS (tools/asset-versions.py) are hard-linked from it too,
# so each release has them. What runs on the server goes to sh on its standard
# input, whatever the login shell there is.
ATOMIC_KEEP ?= 3

#
# Run by hand, it takes the build lock as deploy-rsync-inplace does (D04).
deploy-rsync-atomic:
	@$(WITH_LOCK) $(MAKE) --no-print-directory deploy-rsync-atomic-locked

deploy-rsync-atomic-locked: deploy-target-check
	@set -e; \
	 rel="$(VPS_DOCROOT).releases"; \
	 ts=$$(date -u +%Y%m%dT%H%M%SZ); \
	 echo "deploy: atomic release $$ts under $$rel"; \
	 unfinished() { \
	   echo "[ \"\$$(readlink -f '$(VPS_DOCROOT)')\" = \"\$$(readlink -f '$$rel/$$ts')\" ] || rm -rf '$$rel/$$ts'" \
	     | ssh "$(strip $(VPS_USER))@$(strip $(VPS_HOST))" sh -s || true; \
	   echo "deploy: release $$ts was not published; its directory on the server is removed" >&2; \
	   exit 1; \
	 }; \
	 keep=$$(python3 $(call tool,asset-versions.py) retained _site); \
	 printf '%s\n' "test -L '$(VPS_DOCROOT)' || { \
	     echo 'deploy: $(VPS_DOCROOT) is not a symlink — run the one-time server step in the Makefile' >&2; exit 1; }" \
	   "mkdir -p '$$rel'" | ssh "$(strip $(VPS_USER))@$(strip $(VPS_HOST))" sh -s; \
	 prev=$$(echo "readlink -f '$(VPS_DOCROOT)' 2>/dev/null || true" | ssh "$(strip $(VPS_USER))@$(strip $(VPS_HOST))" sh -s); \
	 linkdest=""; \
	 if [ -n "$$prev" ]; then linkdest="--link-dest=$$prev"; fi; \
	 python3 $(call tool,asset-versions.py) attempt _site; \
	 python3 $(call tool,build-provenance.py) check; \
	 rsync -az $(RSYNC_INFO) --delete $$linkdest _site/ "$(strip $(VPS_USER))@$(strip $(VPS_HOST)):$$rel/$$ts/" || unfinished; \
	 python3 $(call tool,build-provenance.py) check || unfinished; \
	 { echo 'set -e'; \
	   if [ -n "$$prev" ]; then for kept in $$keep; do \
	     echo "if [ -e '$$prev/$$kept' ]; then mkdir -p '$$rel/$$ts/$$(dirname "$$kept")'; cp -al '$$prev/$$kept' '$$rel/$$ts/$$kept'; fi"; \
	   done; fi; \
	   echo "test -s '$$rel/$$ts/index.html'"; \
	   echo "ln -sfn '$$rel/$$ts' '$(VPS_DOCROOT).new'"; \
	   echo "mv -Tf '$(VPS_DOCROOT).new' '$(VPS_DOCROOT)'"; \
	   echo "live=\$$(readlink -f '$(VPS_DOCROOT)')"; \
	   echo "for old in \$$(ls -1d '$$rel'/*/ 2>/dev/null | sed 's:/\$$::' | grep -E '/[0-9]{8}T[0-9]{6}Z\$$' | sort -r | tail -n +$$(( $(ATOMIC_KEEP) + 1 ))); do [ \"\$$(readlink -f \"\$$old\")\" = \"\$$live\" ] || rm -rf \"\$$old\"; done"; \
	 } | ssh "$(strip $(VPS_USER))@$(strip $(VPS_HOST))" sh -s || unfinished; \
	 python3 $(call tool,asset-versions.py) deployed _site; \
	 echo "deploy: $(VPS_DOCROOT) now points at $$rel/$$ts (keeping $(ATOMIC_KEEP) releases)"

# Escape hatch: the old behaviour — full rebuild, then deploy. The
# freshness triggers in tools/build-freshness.sh make this rarely
# necessary; reach for it when local state looks suspicious.
# One lock across both, so a running watch cannot rebuild between them.
deploy-clean:
	@$(WITH_LOCK) $(MAKE) --no-print-directory clean deploy
