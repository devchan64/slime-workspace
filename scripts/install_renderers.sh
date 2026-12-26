#!/usr/bin/env bash
# Run from slime-workflow. Reproduce the pinned renderer releases in a disposable tree.
set -euo pipefail
# The installer compares the release to these tracked manifests. Never overwrite edits.
for manifest in gui/ui/map/vendor/field-renderer/manifest.yaml gui/ui/battle/vendor/battle-renderer/manifest.yaml; do
  if [[ ! -e "$manifest" ]]; then
    git checkout-index -- "$manifest"
  fi
done
if [[ -n ${SLIME_RENDERER_RELEASE_PATH:-} ]]; then
  exec ./scripts/workflow.sh setup --scope renderer
fi
mkdir -p .tmp
build_root=$(mktemp -d "$PWD/.tmp/renderer.XXXXXXXX")
trap 'rm -rf -- "$build_root"' EXIT
mkdir "$build_root/slime-frontend" "$build_root/slime-assets"
git -C ../slime-frontend archive b23e066cde6ffff60156885850768882566ff5d0 | tar -xf - -C "$build_root/slime-frontend"
git -C ../slime-assets archive e7d9f83ee6fc1cea2235a6c64659b4c86b932b00 | tar -xf - -C "$build_root/slime-assets"
runtime=${VIRTUAL_ENVIRONMENT_PATH:-.venv}
runtime_bin=$(cd "$runtime/bin" && pwd -P)
export PATH="$runtime_bin:$PATH"
npm ci --prefix "$build_root/slime-frontend"
npm --prefix "$build_root/slime-frontend" run build:field-renderer
npm --prefix "$build_root/slime-frontend" run build:battle-renderer
SLIME_RENDERER_RELEASE_PATH="$build_root/slime-frontend/.tmp" ./scripts/workflow.sh setup --scope renderer
