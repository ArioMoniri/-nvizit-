#!/bin/bash
# usage: trymerge.sh <pr>  — merges only if all checks succeeded/skipped and state clean
n=$1; R=repos/ArioMoniri/-nvizit-
sha=$(gh api $R/pulls/$n --jq '.head.sha'); st=$(gh api $R/pulls/$n --jq '.mergeable_state'); merged=$(gh api $R/pulls/$n --jq '.merged')
[ "$merged" = true ] && { echo "$n already merged"; exit 0; }
c=$(gh api "$R/commits/$sha/check-runs?per_page=100" --jq '[.check_runs[]|.conclusion // .status]|group_by(.)|map("\(.[0])=\(length)")|join(" ")')
echo "$n $st $c"
if [ "$st" = clean ] && ! echo "$c" | grep -qE "in_progress|queued|failure|cancelled|timed_out"; then
  gh api -X POST $R/pulls/$n/ccr/ready_for_review >/dev/null
  gh api -X PUT $R/pulls/$n/merge -f merge_method=squash -f sha=$sha --jq '"merged \(.sha)"'
fi
