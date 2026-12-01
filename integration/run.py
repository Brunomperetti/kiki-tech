"""Run from Linux/WSL2. Explicit local Docker socket, clean env, no .env/overrides."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = [
    "docker",
    "--host=unix:///var/run/docker.sock",
    "compose",
    "--env-file",
    "/dev/null",
    "--project-directory",
    str(ROOT / "integration"),
    "--file",
    str(ROOT / "integration/compose.yaml"),
    "--project-name",
    "kiki-tech-integration",
]


def clean_environment(*, build=False, browser=False):
    # Never pass application variables, .env, Docker endpoint/TLS/context selectors.
    allowed = {"PATH", "HOME", "DOCKER_CONFIG", "XDG_RUNTIME_DIR"}
    if build:
        allowed |= {
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "NO_PROXY",
            "ALL_PROXY",
            "http_proxy",
            "https_proxy",
            "no_proxy",
            "all_proxy",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
            "CODEX_PROXY_CERT",
        }
    result = {key: value for key, value in os.environ.items() if key in allowed}
    if browser and os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"):
        executable = Path(os.environ["PLAYWRIGHT_CHROMIUM_EXECUTABLE"])
        if not executable.is_absolute() or not executable.is_file():
            raise RuntimeError("El navegador de prueba requiere una ruta absoluta existente.")
        result["PLAYWRIGHT_CHROMIUM_EXECUTABLE"] = str(executable)
    if build:
        directory = ROOT / ".integration-runtime/buildx"
        directory.mkdir(parents=True, exist_ok=True)
        result["BUILDX_CONFIG"] = str(directory)
    return result


def compose(*arguments, capture=False, build=False):
    return subprocess.run(
        COMPOSE + list(arguments),
        check=True,
        cwd=ROOT,
        env=clean_environment(build=build),
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )


def verify_containers(*, stage3=False):
    ids = compose("ps", "-q", capture=True).stdout.split()
    if len(ids) != 4:
        raise RuntimeError(
            "Se requieren PostgreSQL, backend, lector y recolector simulado locales."
        )
    result = subprocess.run(
        ["docker", "--host=unix:///var/run/docker.sock", "inspect", *ids],
        check=True,
        env=clean_environment(),
        capture_output=True,
        text=True,
    )
    for container in json.loads(result.stdout):
        host = container["HostConfig"]
        if stage3 and container["Config"]["Labels"].get("com.docker.compose.service") == "parser":
            expected_caps = {"SYS_CHROOT", "SETUID", "SETGID", "CHOWN", "FOWNER"}
            actual_caps = {value.removeprefix("CAP_") for value in (host.get("CapAdd") or [])}
            if actual_caps != expected_caps or container["Config"]["User"] != "0:0" or "ALL" not in (host.get("CapDrop") or []):
                raise RuntimeError("El lector stage3 no conserva la frontera exacta de privilegios.")
            if any(entry.partition("=")[0] in {"DATABASE_URL", "APP_SESSION_SECRET", "ECOMM_APP_API_TOKEN", "KIKI_AI_API_KEY", "ML_CLIENT_SECRET"} for entry in container["Config"]["Env"]):
                raise RuntimeError("Credenciales o base de datos prohibidas en el lector stage3.")
        if container["Config"]["Labels"].get(
            "com.docker.compose.service"
        ) == "collector" and (
            host["Memory"] != 128 * 1024 * 1024
            or host["PidsLimit"] != 16
            or host["NanoCpus"] != 1_000_000_000
        ):
            raise RuntimeError("Recolector sin límites esperados.")
        if container["Config"]["Labels"].get(
            "com.docker.compose.service"
        ) == "parser" and (
            host["Memory"] != 384 * 1024 * 1024
            or host["PidsLimit"] != 16
            or host["NanoCpus"] != 1_000_000_000
        ):
            raise RuntimeError("Lector sin límites de memoria, CPU o procesos.")
        if (
            host["NetworkMode"] != "none"
            or host["Privileged"]
            or host.get("PortBindings")
        ):
            raise RuntimeError(
                "Contenedor sin aislamiento de red; ejecución cancelada."
            )
        if (
            not host["ReadonlyRootfs"]
            or "no-new-privileges:true" not in host["SecurityOpt"]
        ):
            raise RuntimeError("Contenedor sin endurecimiento esperado.")
    print(
        "Aislamiento Docker verificado: network=none, sin puertos ni privilegios, raíz de sólo lectura."
    )


def build_stage3_reader():
    """Build the existing production Dockerfile solely as an offline test reader."""
    subprocess.run(
        ["docker", "--host=unix:///var/run/docker.sock", "build",
         "--file", str(ROOT / "backend/Dockerfile"),
         "--secret", "id=proxy_ca,src=/etc/ssl/certs/ca-certificates.crt",
         "--tag", "kiki-tech-production:stage3-test", str(ROOT / "backend")],
        cwd=ROOT, env=clean_environment(build=True), check=True,
    )


def runtime_directory():
    directory = ROOT / ".integration-runtime"
    api = directory / "api"
    for path in (directory, api, directory / "documents", directory / "discovery"):
        if path.is_symlink():
            raise RuntimeError("Directorio de ejecución simbólico rechazado.")
        path.mkdir(mode=0o700, exist_ok=True)
        if path.stat().st_uid != os.getuid():
            raise RuntimeError("El directorio local debe pertenecer al usuario actual.")
        path.chmod(0o700)
    if os.getuid() != 1000:
        raise RuntimeError(
            "Este entorno requiere UID 1000 (Linux/WSL2); no cambiar permisos para eludirlo."
        )
    return api


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "build",
            "up",
            "test",
            "legacy-test",
            "browser-test",
            "down",
            "status",
        ],
    )
    parser.add_argument("--enrichment", action="store_true", help="Con --stage4: enriquecimiento y permisos con IA simulada, sin consumo externo.")
    parser.add_argument("--stage4", action="store_true", help="Revisión comercial sintética de 20 variantes en PG18 aislado.")
    parser.add_argument("--presentation", action="store_true", help="Presentación: canales sintéticos y documentos pendientes de revisión.")
    parser.add_argument("--production-compat", action="store_true", help="Build productivo contra PostgreSQL descartable; sin proveedores ni datos reales.")
    parser.add_argument("--connections", action="store_true", help="Conexiones: servicios originales con dobles locales, sin red.")
    parser.add_argument("--autonomous", action="store_true", help="Escenario 2R: 5000 variantes sintéticas y ejecución backend.")
    parser.add_argument("--batches", action="store_true", help="Escenario documental sintético para lotes (up/browser-test).")
    parser.add_argument("--channels", action="store_true", help="Cargar escenario de canales sintético (sólo up/browser-test).")
    parser.add_argument("--stage3", action="store_true", help="Etapa 3: pipeline con fabricante HTTP/DNS simulado y perfil /v2/ aislado (up/browser-test).")
    arguments = parser.parse_args()
    command = arguments.command
    if arguments.enrichment and (not arguments.stage4 or command not in {"up", "browser-test"}):
        parser.error("--enrichment requiere --stage4 y up/browser-test aislado.")
    if arguments.stage3 and (command not in {"up", "browser-test"} or any((arguments.production_compat, arguments.connections, arguments.presentation, arguments.autonomous, arguments.batches, arguments.channels, arguments.stage4))):
        parser.error("--stage3 requiere up/browser-test y un escenario independiente.")
    if arguments.stage4 and (command not in {"up", "browser-test"} or any((arguments.production_compat, arguments.connections, arguments.presentation, arguments.autonomous, arguments.batches, arguments.channels, arguments.stage3))):
        parser.error("--stage4 requiere up/browser-test y escenario sintético independiente.")
    if arguments.production_compat and (command not in {"up", "browser-test"} or any((arguments.connections,arguments.presentation,arguments.autonomous,arguments.batches,arguments.channels))):
        parser.error("--production-compat requiere up/browser-test y escenario independiente.")
    if arguments.connections and (command not in {"up", "browser-test"} or any((arguments.presentation, arguments.autonomous, arguments.batches, arguments.channels))):
        parser.error("--connections requiere up/browser-test y un escenario independiente.")
    if arguments.presentation and (command not in {"up", "browser-test"} or arguments.autonomous or arguments.batches or arguments.channels):
        parser.error("--presentation requiere up/browser-test y no se combina con otros escenarios.")
    if arguments.autonomous and (command not in {"up", "browser-test"} or arguments.batches or arguments.channels):
        parser.error("--autonomous requiere up/browser-test y un escenario independiente.")
    if arguments.batches and (command not in {"up", "browser-test"} or arguments.channels):
        parser.error("--batches requiere up/browser-test y no se combina con --channels.")
    if arguments.channels and command not in {"up", "browser-test"}:
        parser.error("--channels sólo es válido para up o browser-test en el entorno descartable.")
    if arguments.stage3 or arguments.stage4:
        COMPOSE.extend(["--file", str(ROOT / "integration/stage3.compose.yaml")])
    if arguments.stage4:
        COMPOSE.extend(["--file", str(ROOT / "integration/stage4.compose.yaml")])
    if command == "build":
        subprocess.run(
            ["npm", "run", "build:integration"],
            cwd=ROOT / "frontend",
            env=clean_environment(),
            check=True,
        )
        compose("build", "backend", build=True)
        # Runtime pull_policy stays "never"; only this explicit setup step may download.
        compose("pull", "--policy", "missing", "postgres", build=True)
    elif command in {"up", "test", "legacy-test", "browser-test"}:
        production_profile = arguments.production_compat or arguments.stage3 or arguments.stage4
        frontend_file = ROOT / ("frontend/.production-dist/index.html" if production_profile else "frontend/.integration-dist/integration.html")
        if not frontend_file.is_file():
            raise RuntimeError(
                "Falta el frontend aislado requerido; ejecutá build:production para /v2/ o integration/run.py build para integración."
            )
        directory = runtime_directory()
        (directory / "production-compat-mode").write_text("isolated-only" if production_profile else "off")
        (directory / "stage3-mode").write_text("local-synthetic" if arguments.stage3 else "off")
        (directory / "stage4-mode").write_text("synthetic-commercial" if arguments.stage4 else "off")
        if arguments.stage4 and arguments.enrichment:
            (directory / "tn-submission-mode").write_text("offline-hidden-only")
        (directory / "enrichment-mode").write_text("offline-evidence-ai" if arguments.enrichment else "off")
        (directory / "connections-mode").write_text("offline-fixtures" if arguments.connections else "off")
        (directory / "editorial-mode").write_text("backend" if command in {"up", "browser-test"} and not (arguments.stage3 or arguments.stage4) else "manual")
        (directory / "editorial-workers").write_text("1")
        try:
            if arguments.stage3 or arguments.stage4:
                build_stage3_reader()
            compose("up", "--detach", "--no-build", "--wait", "--wait-timeout", "90")
            verify_containers(stage3=arguments.stage3 or arguments.stage4)
            if arguments.stage3 or arguments.stage4:
                compose("exec", "-T", "backend", "python", "-m", "integration_sandbox.stage3_fixtures", "--verify-reader")
            if arguments.presentation:
                compose("exec", "-T", "backend", "python", "-m", "integration_sandbox.presentation_fixtures")
            if arguments.autonomous:
                compose("exec", "-T", "backend", "python", "-m", "integration_sandbox.editorial_fixtures", "--scale-5000")
            if arguments.batches:
                compose("exec", "-T", "backend", "python", "-m", "integration_sandbox.editorial_fixtures")
            if arguments.channels:
                compose("exec", "-T", "backend", "python", "-m", "integration_sandbox.channel_fixtures")
            if command in {"test", "legacy-test"}:
                # Fresh guarded Python processes inside the already verified offline backend.
                # Avoid starting another identical container for each test module.
                module = "verify" if command == "test" else "legacy_tests"
                compose(
                    "exec",
                    "-T",
                    "backend",
                    "python",
                    "-m",
                    "integration_sandbox." + module,
                )
                if command == "test":
                    compose(
                        "exec",
                        "-T",
                        "backend",
                        "python",
                        "-m",
                        "integration_sandbox.editor_checks",
                    )
                    compose(
                        "exec",
                        "-T",
                        "backend",
                        "python",
                        "-m",
                        "integration_sandbox.research_checks",
                    )
                    compose(
                        "exec",
                        "-T",
                        "backend",
                        "python",
                        "-m",
                        "integration_sandbox.proposal_checks",
                    )
                    compose(
                        "exec",
                        "-T",
                        "backend",
                        "python",
                        "-m",
                        "integration_sandbox.document_checks",
                    )
                    compose(
                        "exec",
                        "-T",
                        "backend",
                        "python",
                        "-m",
                        "integration_sandbox.assisted_checks",
                    )
                    for checks in (
                        "dashboard_checks",
                        "channel_checks",
                        "catalog_operations_checks",
                        "editorial_checks",
                        "autonomous_checks",
                        "documental_workspace_checks",
                        "v2_checks",
                        "activation_checks",
                        "preflight_checks",
                        "connector_checks",
                        "connection_checks",
                        "pilot_checks",
                        "mama_checks",
                        "hileret_checks",
                        "hileret_authentic_checks",
                    ):
                        compose(
                            "exec",
                            "-T",
                            "backend",
                            "python",
                            "-m",
                            "integration_sandbox." + checks,
                        )
                    subprocess.run([sys.executable, str(ROOT / "integration/test_batch_restart.py")], check=True, env=clean_environment())
                    subprocess.run([sys.executable, str(ROOT / "integration/test_autonomous_restart.py")], check=True, env=clean_environment())
                    subprocess.run(
                        [sys.executable, str(ROOT / "integration/test_gateway.py")],
                        check=True,
                        env=clean_environment(),
                    )
            elif command == "browser-test":
                # Runs its own gateway and Playwright against the actual isolated backend.
                subprocess.run(
                    [sys.executable, str(ROOT / "integration/browser_tests.py"), *(["--enrichment"] if arguments.enrichment else []), *(["--stage3"] if arguments.stage3 else ["--stage4"] if arguments.stage4 else ["--production-compat"] if arguments.production_compat else ["--connections"] if arguments.connections else ["--presentation"] if arguments.presentation else ["--channels"] if arguments.channels else ["--batches"] if arguments.batches else ["--autonomous"] if arguments.autonomous else [])],
                    check=True,
                    env=clean_environment(browser=True),
                )
            else:
                for _ in range(60):
                    if (directory / "api.sock").exists() and (
                        directory / "tls-cert.pem"
                    ).exists():
                        break
                    time.sleep(0.5)
                else:
                    raise RuntimeError(
                        "El backend no creó su socket/certificado local."
                    )
                subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "integration/gateway.py"),
                        str(directory),
                    ],
                    check=True,
                    env=clean_environment(),
                )
        except (subprocess.CalledProcessError, RuntimeError):
            # Only synthetic containers; retain the startup reason before their removal.
            compose("logs", "--tail", "80", "postgres", "backend")
            raise
        finally:
            # Only this fixed project. tmpfs data and sessions disappear when stopped.
            compose("down", "--volumes")
            (directory / "connections-mode").write_text("off")
            (directory / "production-compat-mode").write_text("off")
            (directory / "stage3-mode").write_text("off")
            (directory / "stage4-mode").write_text("off")
            (directory / "enrichment-mode").write_text("off")
    elif command == "down":
        compose("down", "--volumes")
    else:
        compose("ps")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
