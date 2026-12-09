"""Backup logico do esquema public. Execute na raiz do Louvor APP."""
import argparse
import hashlib
import os
from datetime import datetime
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_TABLES = (
    "django_migrations", "usuarios_user", "igrejas_church", "equipe_team",
    "escalas_event", "escalas_eventassignment", "musicas_song",
)


def load_connection():
    from dotenv import load_dotenv

    env_path = ROOT / os.environ.get("DJANGO_ENV_FILE", ".env")
    load_dotenv(env_path, override=False)
    names = ("HOST", "PORT", "NAME", "USER", "PASSWORD")
    missing = [f"DB_{name}" for name in names if not os.environ.get(f"DB_{name}")]
    if missing:
        raise ValueError("Variaveis ausentes: " + ", ".join(missing))
    conn = {name: os.environ[f"DB_{name}"] for name in names}
    if not re.fullmatch(r"[A-Za-z0-9.-]+", conn["HOST"]):
        raise ValueError("DB_HOST invalido; informe apenas o host.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", conn["NAME"]):
        raise ValueError("DB_NAME deve conter somente o nome do banco.")
    if not conn["PORT"].isdigit() or not 1 <= int(conn["PORT"]) <= 65535:
        raise ValueError("DB_PORT invalida.")
    if conn["PORT"] == "6543" and "pooler.supabase.com" in conn["HOST"]:
        raise ValueError("Use a conexao Session pooler (porta 5432), nao Transaction pooler.")
    return conn


def find_tools(bin_dir):
    tools = []
    for name in ("pg_dump", "pg_restore"):
        path = shutil.which(name, path=str(bin_dir)) if bin_dir else shutil.which(name)
        if not path:
            raise ValueError(f"{name} nao encontrado. Instale as ferramentas PostgreSQL e ajuste o PATH ou use --pg-bin.")
        tools.append(path)
    return tools


def dump_environment(conn):
    # Do not pass the password in a command line or keep it in the backup directory.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PG")}
    env.pop("DB_PASSWORD", None)
    env.update(PGPASSWORD=conn["PASSWORD"], PGSSLMODE="require", PGCONNECT_TIMEOUT="20")
    # Optional certificate validation using the official Supabase CA certificate.
    if os.environ.get("PGSSLROOTCERT"):
        env.update(PGSSLROOTCERT=os.environ["PGSSLROOTCERT"], PGSSLMODE="verify-full")
    return env


def check_archive(restore, path):
    result = subprocess.run([restore, "--list", str(path)], check=True, stdout=subprocess.PIPE)
    toc = result.stdout.decode("utf-8", errors="replace")
    missing = [t for t in REQUIRED_TABLES if not re.search(r"\bTABLE DATA\s+public\s+" + re.escape(t) + r"\b", toc)]
    if missing:
        raise ValueError("Tabelas esperadas ausentes do arquivo: " + ", ".join(missing))
    # Read/decompress the whole archive without executing its SQL or connecting to any DB.
    subprocess.run([restore, "--file=-", str(path)], check=True, stdout=subprocess.DEVNULL)


def make_backup(conn, tools, folder):
    folder = folder.resolve()
    if folder == ROOT or ROOT in folder.parents:
        raise ValueError("A pasta de backup deve ficar fora do repositorio Git.")
    folder.mkdir(parents=True, exist_ok=True)
    dump, restore = tools
    stem = "louvor_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    archive = folder / (stem + ".backup")
    partial = folder / (stem + ".partial")
    checksum = folder / (stem + ".backup.sha256")
    checksum_partial = folder / (stem + ".sha256.partial")
    try:
        args = [dump, "--format=custom", "--schema=public", "--no-password",
                "--host", conn["HOST"], "--port", conn["PORT"],
                "--username", conn["USER"], "--dbname", conn["NAME"],
                "--file", str(partial)]
        subprocess.run(args, env=dump_environment(conn), check=True)
        if not partial.is_file() or not partial.stat().st_size:
            raise ValueError("Arquivo de backup vazio ou ausente.")
        check_archive(restore, partial)
        with partial.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        checksum_partial.write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        partial.replace(archive)
        try:
            checksum_partial.replace(checksum)
        except OSError:
            archive.unlink(missing_ok=True)
            raise
        return archive, checksum
    finally:
        partial.unlink(missing_ok=True)
        checksum_partial.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, help="Pasta bin do PostgreSQL, se nao estiver no PATH")
    parser.add_argument("--output", type=Path, default=Path.home() / "LouvorBackups")
    args = parser.parse_args()
    try:
        conn = load_connection()
        tools = find_tools(args.pg_bin)
        print(f"Origem: {conn['HOST']}:{conn['PORT']} / {conn['NAME']}")
        print(f"Destino: {args.output.resolve()}")
        print("Escopo: esquema public (estrutura e dados). Nenhuma restauracao sera executada.")
        if input("Confira a origem e digite BACKUP para continuar: ").strip() != "BACKUP":
            print("Operacao cancelada.")
            return 1
        archive, checksum = make_backup(conn, tools, args.output)
        print(f"Backup gerado e leitura do arquivo validada: {archive}")
        print(f"Tamanho: {archive.stat().st_size:,} bytes")
        print(f"SHA-256: {checksum}")
        print("Ainda e necessario testar a restauracao em um banco separado.")
        return 0
    except subprocess.CalledProcessError as exc:
        print(f"Falha em uma ferramenta PostgreSQL (codigo {exc.returncode}). Backup nao confirmado.", file=sys.stderr)
    except (OSError, ValueError, ImportError, EOFError, KeyboardInterrupt) as exc:
        print(f"Backup nao concluido: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
