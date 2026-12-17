#!/usr/bin/env bash
set -euo pipefail

# run_agent.sh
# Adaptador portable para ejecutar cualquier agente CLI (o modo manual)
# usando los perfiles y prompts de la factoría.

resolve_runner() {
  local role="$1"
  local role_env_suffix role_var
  role_env_suffix="${role^^}"
  role_env_suffix="${role_env_suffix//-/_}"
  role_var="AGENT_RUNNER_${role_env_suffix}"
  printf '%s' "${!role_var:-${AGENT_RUNNER:-codex}}"
}

check_runner_available() {
  local role="$1"
  local runner sandbox_mode
  runner="$(resolve_runner "$role")"
  sandbox_mode="${AGENT_SANDBOX:-none}"

  case "$sandbox_mode" in
    none|cli)
      ;;
    docker)
      if ! command -v docker >/dev/null 2>&1; then
        echo "Error: AGENT_SANDBOX=docker requiere 'docker' instalado en PATH." >&2
        return 1
      fi
      ;;
    *)
      echo "Error: AGENT_SANDBOX '$sandbox_mode' no soportado (use: none, cli, docker)." >&2
      return 1
      ;;
  esac

  case "$runner" in
    codex|claude|gemini|agy)
      if ! command -v "$runner" >/dev/null 2>&1; then
        echo "Error: El CLI '$runner' (para rol '$role') no está instalado o no está en PATH." >&2
        return 1
      fi
      ;;
    custom)
      if [[ -z "${AGENT_CMD:-}" ]]; then
        echo "Error: AGENT_RUNNER=custom requiere definir la variable AGENT_CMD." >&2
        return 1
      fi
      ;;
    manual)
      return 0
      ;;
    *)
      echo "Error: AGENT_RUNNER '$runner' no soportado (use: codex, claude, gemini, agy, custom, manual)." >&2
      return 1
      ;;
  esac
}

if [[ "${1:-}" == "--check" ]]; then
  if [[ $# -lt 2 || -z "${2:-}" ]]; then
    echo "Uso: $0 --check <role>" >&2
    exit 1
  fi
  check_runner_available "$2"
  exit 0
fi

if [[ $# -lt 3 ]]; then
  echo "Uso: $0 <role> <profile_path> <prompt>" >&2
  echo "     $0 --check <role>" >&2
  echo "Variables: AGENT_RUNNER (codex|claude|gemini|agy|custom|manual), AGENT_RUNNER_<ROLE>, AGENT_CMD" >&2
  exit 1
fi

ROLE="$1"
PROFILE_PATH="$2"
PROMPT="$3"

if [[ ! -f "$PROFILE_PATH" ]]; then
  echo "Error: No existe el perfil $PROFILE_PATH" >&2
  exit 1
fi

RUNNER="$(resolve_runner "$ROLE")"
SANDBOX_MODE="${AGENT_SANDBOX:-none}"

case "$SANDBOX_MODE" in
  none|cli|docker)
    ;;
  *)
    echo "Error: AGENT_SANDBOX '$SANDBOX_MODE' no soportado (use: none, cli, docker)." >&2
    exit 1
    ;;
esac

build_combined_prompt() {
  local profile_content
  profile_content="$(cat "$PROFILE_PATH")"
  printf '%s\n\n---\n\n%s' "$profile_content" "$PROMPT"
}

run_in_sandbox_if_docker() {
  if [[ "$SANDBOX_MODE" == "docker" ]]; then
    if ! command -v docker >/dev/null 2>&1; then
      echo "Error: AGENT_SANDBOX=docker requiere 'docker' instalado en PATH." >&2
      return 1
    fi
    docker run --rm \
      --network "${AGENT_DOCKER_NETWORK:-none}" \
      -v "$(pwd):/workspace" \
      -w /workspace \
      "${AGENT_DOCKER_IMAGE:-node:20-slim}" \
      "$@"
  else
    "$@"
  fi
}

execute_runner() {
  local extra_flags=()
  if [[ "$SANDBOX_MODE" == "cli" ]]; then
    case "$RUNNER" in
      codex)
        extra_flags=(--sandbox workspace-write)
        ;;
      agy)
        extra_flags=(--sandbox)
        ;;
      manual)
        extra_flags=()
        ;;
      *)
        echo "Error: AGENT_SANDBOX=cli no está soportado para '$RUNNER' (use AGENT_SANDBOX=docker)." >&2
        return 1
        ;;
    esac
  fi

  case "$RUNNER" in
    codex)
      run_in_sandbox_if_docker codex exec \
        "${extra_flags[@]}" \
        --instructions "$PROFILE_PATH" \
        --prompt "$PROMPT"
      ;;
    claude)
      run_in_sandbox_if_docker claude -p "$PROMPT" --append-system-prompt "$(cat "$PROFILE_PATH")"
      ;;
    gemini)
      run_in_sandbox_if_docker gemini -p "$(build_combined_prompt)"
      ;;
    agy)
      run_in_sandbox_if_docker agy --print "$(build_combined_prompt)" --mode auto "${extra_flags[@]}"
      ;;
    custom)
      if [[ -z "${AGENT_CMD:-}" ]]; then
        echo "Error: AGENT_RUNNER=custom requiere definir la variable AGENT_CMD." >&2
        return 1
      fi
      export AGENT_ROLE="$ROLE"
      export AGENT_PROFILE_PATH="$PROFILE_PATH"
      export AGENT_PROMPT="$PROMPT"
      run_in_sandbox_if_docker bash -c "$AGENT_CMD"
      ;;
    manual)
      echo "=== MODO MANUAL (sin ejecución CLI automática) ==="
      echo "ROLE: $ROLE"
      echo "WORKDIR: $(pwd)"
      echo "PROFILE_PATH: $PROFILE_PATH"
      echo "SANDBOX: $SANDBOX_MODE"
      echo "OKF_SKILLS_PATH: ${OKF_SKILLS_PATH:-}"
      echo "OKF_RETRIEVER_PATH: ${OKF_RETRIEVER_PATH:-}"
      echo "--- PROMPT ---"
      printf '%s\n' "$PROMPT"
      ;;
    *)
      echo "Error: AGENT_RUNNER '$RUNNER' no soportado (use: codex, claude, gemini, agy, custom, manual)." >&2
      return 1
      ;;
  esac
}

if [[ -n "${AGENT_LOG_DIR:-}" ]]; then
  mkdir -p "$AGENT_LOG_DIR"
  LOG_FILE="${AGENT_LOG_DIR}/${ROLE}.log"
  META_FILE="${AGENT_LOG_DIR}/${ROLE}.meta.json"
  START_TS="$(date +%s)"
  TIMESTAMP_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

  set +e
  execute_runner 2>&1 | tee "$LOG_FILE"
  EXEC_RC=${PIPESTATUS[0]}
  set -e

  DURATION_SEC=$(( $(date +%s) - START_TS ))
  cat <<EOF > "$META_FILE"
{
  "role": "${ROLE}",
  "runner": "${RUNNER}",
  "exit_code": ${EXEC_RC},
  "duration_seconds": ${DURATION_SEC},
  "timestamp_utc": "${TIMESTAMP_UTC}",
  "log_file": "${LOG_FILE}"
}
EOF
  exit "$EXEC_RC"
fi

execute_runner
