#!/usr/bin/env bash
# Shared local Docker and ownership checks. Caller supplies context, engine_id,
# project and owner. All Docker calls use the selected local context.
docker_local() {
  env -i PATH="$PATH" HOME="$HOME" DOCKER_CONFIG="${DOCKER_CONFIG:-$HOME/.docker}" \
    docker --context "$engine_context" "$@"
}

select_local_engine() {
  if [[ -n ${DOCKER_HOST:-} || -n ${DOCKER_CONTEXT:-} ]]; then
    echo "Unset DOCKER_HOST and DOCKER_CONTEXT to use the local Docker context." >&2
    return 1
  fi
  engine_context=$(docker context show)
  local endpoint
  endpoint=$(docker context inspect "$engine_context" --format '{{.Endpoints.docker.Host}}')
  case "$endpoint" in
    unix://*|npipe://*) ;;
    *) echo "A local Docker socket is required." >&2; return 1 ;;
  esac
  engine_id=$(docker_local info --format '{{.ID}}')
  [[ -n "$engine_id" ]]
}

check_project_owner() {
  : "${project:?}" "${owner:?}"
  local kind ids id label
  for kind in container network volume; do
    case "$kind" in
      container) ids=$(docker_local ps -aq --filter "label=com.docker.compose.project=$project") ;;
      network) ids=$(docker_local network ls -q --filter "label=com.docker.compose.project=$project") ;;
      volume) ids=$(docker_local volume ls -q --filter "label=com.docker.compose.project=$project") ;;
    esac
    while IFS= read -r id; do
      [[ -n "$id" ]] || continue
      label=$(docker_local "$kind" inspect "$id" --format '{{index .Labels "modora.owner"}}' 2>/dev/null) ||
        label=$(docker_local inspect "$id" --format '{{index .Config.Labels "modora.owner"}}') || return 1
      if [[ "$label" != "$owner" ]]; then
        echo "Refusing to operate on a resource with a different owner." >&2
        return 1
      fi
    done <<< "$ids"
  done
}
