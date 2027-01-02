#!/usr/bin/env bash
# Netlify runs this before each build (see "ignore" in netlify.toml).
#   exit 0 -> skip the build: nothing on the live site would change, so no credits are used
#   exit 1 -> build as usual
#
# The build is skipped ONLY when every changed file is a column or Watch & Listen post that is a
# draft now AND was a draft before (or is brand new), a newly uploaded photo (it only shows up once
# a post using it is published, which builds anyway), or a file the Netlify build never uses: the
# data scripts and their settings that run on GitHub (scores, box scores, Pinoy Imports, Pinoy
# College, NBA cards), the PC's .bat files, and the README. Publishing a draft, unpublishing or
# deleting a post, replacing or deleting a photo, or any change to the website or its page builder
# always builds.

OLD="${CACHED_COMMIT_REF:-}"   # the commit of the last build
NEW="${COMMIT_REF:-HEAD}"      # the commit being built now

if [ -z "$OLD" ] || [ "$OLD" = "$NEW" ]; then
  echo "First build or rebuild: building."; exit 1
fi

CHANGED="$(git diff --name-status --no-renames "$OLD" "$NEW" 2>/dev/null)" || { echo "Can't compare commits: building."; exit 1; }
if [ -z "$CHANGED" ]; then
  echo "No file changes found: building."; exit 1
fi

# Does this post have "draft: true" in its settings (the part between the --- lines) at this commit?
is_draft() {
  git show "$1:$2" 2>/dev/null | tr -d '\r' | awk '
    NR == 1 && $0 != "---" { exit 1 }
    NR > 1 && $0 == "---"  { done = 1; exit }
    /^draft:[ \t]*true[ \t\r]*$/ { draft = 1 }
    END { exit !(draft) }'
}
existed() { git cat-file -e "$1:$2" 2>/dev/null; }

while IFS=$'	' read -r status f; do
  [ -z "$f" ] && continue
  case "$f" in
    website/images/uploads/*)
      if [ "$status" = "A" ]; then continue; fi
      echo "Changed: $f (photo replaced or deleted): building."; exit 1 ;;
    website/columns/posts/*.md|website/series/*/*.md|website/media/posts/*.md) ;;
    # Used only by the GitHub data job or this PC, never by the Netlify build (build_pages.py,
    # embeds.py, requirements-site.txt, netlify.toml and website/ are NOT in this list):
    fetch_scores.py|ncaa.py|pinoys.py|bleague.py|boxscores.py|card.py|make_cards.py|fetch_stats.py|deploy_preview.py|\
    leagues.json|pinoy_imports.json|pinoy_college.json|pinoy_nba.json|pinoy_abroad.json|requirements.txt|README.md|*.bat|*.vbs|\
    .github/*|.gitignore|.gitattributes|fonts/*)
      continue ;;
    *) echo "Changed: $f (not a post): building."; exit 1 ;;
  esac
  if ! is_draft "$NEW" "$f"; then
    echo "Changed: $f (published, or deleted): building."; exit 1
  fi
  if existed "$OLD" "$f" && ! is_draft "$OLD" "$f"; then
    echo "Changed: $f (was published, now a draft): building to take it down."; exit 1
  fi
done <<< "$CHANGED"

echo "Nothing the live site uses changed (only drafts, new photos or data scripts): skipping the build. No Netlify credits used."
exit 0
