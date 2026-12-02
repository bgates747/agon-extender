"""Project-local attempt ownership and atomic publication of complete fixture report sets."""
from contextlib import contextmanager
from hashlib import sha256
import fcntl
import json
import os
import re
from pathlib import Path, PurePosixPath
import secrets
import shutil
import tempfile

from olimex_reports import digest, publish, stat_file, sync_directory


OVERWRITE_REPORTS = "existing"


def replace_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)
    sync_directory(path.parent)


class ReportSet:
    def __init__(self, base, board, job):
        key = sha256((board + "\n" + job["cwd"].casefold()).encode()).hexdigest()[:24]
        self.root = Path(base) / key
        self.root.mkdir(parents=True, exist_ok=True)
        self.paths = job["results"]
        self.policy = job.get("report_retention", "overwrite")
        self.state = self.root / "owner.json"

    @contextmanager
    def lock(self):
        with (self.root / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def prepare(self, origin, manifest, fence, client, discard=None, *, offboard=None):
        with self.lock():
            old = json.loads(self.state.read_text()) if self.state.exists() else {}
            present = {}
            if client is None:
                if discard == OVERWRITE_REPORTS:
                    raise ValueError("Overwrite requires UART access to the declared report files")
                if not offboard or old.get("offboard") == offboard:
                    raise RuntimeError("Restage offboard with a fresh report-absence receipt")
            else:
                present = {p: stat_file(client, p) for p in self.paths}
            remove = []
            for path, metadata in present.items():
                if metadata is None:
                    continue
                if metadata[1] & 16:
                    raise RuntimeError(f"Declared report path is a directory: {path}")
                if discard == OVERWRITE_REPORTS or (
                    discard and discard == old.get("token") and path in old.get("paths", [])
                ):
                    remove.append(path)
                    continue
                previous = Path(old.get("origin", ".")) / "workload.json"
                if (path not in old.get("paths", []) or
                        not fence or old.get("fence") != fence or not previous.is_file() or
                        (previous.parent / "reports-cleared.json").exists() or
                        json.loads(previous.read_text())["token"] != old.get("token")):
                    raise RuntimeError(f"Unidentified SD output {path}. Use --overwrite-reports to replace it.")
                ordinal = old["paths"].index(path)
                if (previous.parent / f"report-{ordinal:02d}" / "cleaned.json").is_file():
                    raise RuntimeError(f"New SD output appeared at {path}. Use --overwrite-reports to replace it.")
                durable = old.get("archives", {}).get(path)
                if durable:
                    copy = Path(durable["file"])
                    if metadata[0] != durable["bytes"]:
                        raise RuntimeError(f"SD output changed at {path}. Use --overwrite-reports to replace it.")
                    if not copy.is_file() or digest(copy) != durable["sha256"]:
                        durable = None
                if not durable:
                    raise RuntimeError(f"Collect attempt {old['token']} first or use --overwrite-reports: {path}")
                remove.append(path)
            if remove:
                publish(origin / "replace-reports.json", {"original": old.get("token"), "paths": remove,
                                                         "discard": discard})
                for path in remove:
                    client.remove_file(path)
            if client is not None and any(stat_file(client, p) is not None for p in self.paths):
                raise RuntimeError("A declared report still exists before RUN")
            token = secrets.token_hex(8)
            number = None
            if self.policy == "numbered":
                runs = self.root / "runs"
                runs.mkdir(exist_ok=True)
                number = 1 + max((int(p.name) for p in runs.iterdir() if p.name.isdecimal()), default=0)
                (runs / f"{number:04}").mkdir()
                sync_directory(runs)
            attempt = {"token": token, "manifest": manifest, "origin": str(origin.resolve()),
                       "paths": self.paths, "policy": self.policy, "number": number, "fence": fence,
                       "offboard": offboard}
            publish(origin / "publication-attempt.json", attempt)
            replace_json(self.state, attempt)
            return attempt

    def clean_collected(self, client, attempt):
        """Same locked run, immediately after publication. Remove only archived outputs."""
        with self.lock():
            owner = json.loads(self.state.read_text())
            if owner["token"] != attempt["token"]:
                raise RuntimeError("Report ownership changed before cleanup")
            for path in attempt["paths"]:
                archive = owner["archives"][path]
                entry = stat_file(client, path)
                if (not entry or entry[1] & 16 or entry[0] != archive["bytes"]
                        or digest(archive["file"]) != archive["sha256"]):
                    raise RuntimeError(f"Report archive or SD entry differs: {path}")
            for path in attempt["paths"]:
                client.remove_file(path)
            if any(stat_file(client, p) is not None for p in attempt["paths"]):
                raise RuntimeError("A collected report still exists after cleanup")
            publish(Path(attempt["origin"]) / "reports-cleared.json", {"token": attempt["token"],
                                                                      "paths": attempt["paths"]})

    def publish(self, attempt, files):
        if list(files) != attempt["paths"] or self.paths != attempt["paths"]:
            raise ValueError("Incomplete report set")
        with self.lock():
            owner = json.loads(self.state.read_text())
            if owner["token"] != attempt["token"]:
                raise RuntimeError("This attempt has been superseded")
            numbered = attempt["number"] is not None
            parent = self.root / "runs" / f"{attempt['number']:04}" if numbered else self.root
            link = parent / "results" if numbered else parent / "current"
            generation = parent / ("set-" + attempt["token"])
            old = link.resolve() if link.is_symlink() else None
            if not generation.is_dir():
                with tempfile.TemporaryDirectory(dir=parent) as tmp:
                    staged = Path(tmp) / "payload"
                    staged.mkdir()
                    for path, source in files.items():
                        if not source.is_file() or not source.stat().st_size:
                            raise ValueError(f"Missing or empty report: {path}")
                        dst = staged / PurePosixPath(path).name
                        shutil.copyfile(source, dst)
                        with dst.open("rb") as stream:
                            os.fsync(stream.fileno())
                    sync_directory(staged)
                    os.rename(staged, generation)
            archives = {}
            for path, source in files.items():
                target = generation / PurePosixPath(path).name
                checksum = digest(source)
                if digest(target) != checksum:
                    raise RuntimeError("Publication generation differs from validated input")
                archives[path] = {"file": str(target), "sha256": checksum, "bytes": target.stat().st_size}
            origin = Path(attempt["origin"])
            intent = origin / "publication-intent.json"
            if not intent.exists():
                publish(intent, {"old": old.name if old and not numbered else None,
                                 "generation": generation.name})
            old_name = json.loads(intent.read_text())["old"]
            receipt = parent / (generation.name + ".json")
            if not receipt.exists():
                publish(receipt, {"origin": str(origin), "files": [
                    {"path": str(src.absolute()), "sha256": archives[path]["sha256"]}
                    for path, src in files.items()]})
            new_link = parent / (".link-" + secrets.token_hex(8))
            new_link.symlink_to(generation.name)
            os.replace(new_link, link)
            sync_directory(parent)
            replace_json(self.state, dict(owner, archives=archives))
            if old_name and old_name != generation.name:
                if not re.fullmatch(r"set-[0-9a-f]{16}", old_name):
                    raise RuntimeError("Unknown superseded publication")
                previous = parent / old_name
                prior_receipt = parent / (old_name + ".json")
                archived = json.loads(prior_receipt.read_text())
                for item in archived["files"]:
                    path = Path(item["path"])
                    if (path.resolve() == path and path.is_relative_to(Path(archived["origin"]).parent)
                            and path.is_file() and digest(path) == item["sha256"]):
                        path.unlink()
                if previous.is_dir():
                    shutil.rmtree(previous)
            if not (origin / "published.json").exists():
                publish(origin / "published.json", {"token": attempt["token"], "results": str(link),
                                                     "files": archives})
            return link
