# Shared by rebuild and rehome. Keep Git running as the invoking user, not sudo.
build_and_save() {
  local arg dry_run=false
  for arg in "$@"; do
    case "$arg" in
      --dry-run|--dry-run=*|-n) dry_run=true ;;
    esac
  done

  if "$dry_run"; then
    "$@"
    return "$?"
  fi

  # Nix flakes omit untracked files. Stage first so new modules join the build;
  # a failed build leaves those edits staged, but never commits or pushes them.
  git -C "$repo" add -A || return "$?"
  "$@" || return "$?"

  echo "$command_name: activation succeeded; saving repository changes"
  git -C "$repo" add -A || return "$?"
  if ! git -C "$repo" diff --cached --quiet; then
    git -C "$repo" commit -m "auto: $command_name $host" || return "$?"
  fi

  # Also retry any previously unpushed commits when this build changed nothing.
  # Use the configured upstream: never pull, rewrite history, or force a push.
  if ! git -C "$repo" push; then
    echo "$command_name: activation succeeded, but push failed; commits remain local. Resolve Git/auth/network issue and retry." >&2
    return 1
  fi
}
