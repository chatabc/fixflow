from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

from fixflow.domain.models import (
    CLONE_STRATEGIES,
    ExecutionResult,
    IssueRef,
    PreparedCommit,
    PublicationResult,
    RepositoryProvenance,
    RepositorySource,
)
from fixflow.runtime.editing import calculate_diff_stats, combine_unified_diffs
from fixflow.runtime.patcher import DeterministicPatcher


DEFAULT_GIT_USER_NAME = "FixFlow Demo"
DEFAULT_GIT_USER_EMAIL = "fixflow@example.local"


class LocalExecutionEngine:
    def __init__(self, command_timeout_seconds: int = 120) -> None:
        self.command_timeout_seconds = command_timeout_seconds
        self.patcher = DeterministicPatcher()

    def prepare_repository(
        self,
        issue: IssueRef,
        workspace: Path,
        branch_name: str,
        repository_source: RepositorySource | None = None,
    ) -> tuple[Path, str | None, RepositoryProvenance]:
        destination = workspace / "repo"
        if destination.exists():
            shutil.rmtree(destination)

        clone_strategy, allow_network_clone, credential_env_var, require_credential = self._resolve_clone_policy(
            issue,
            repository_source,
        )
        credential_present = bool(credential_env_var and os.getenv(credential_env_var))
        cloned_from_source = False
        preparation_mode = ""
        if issue.repository_clone_url:
            preparation_mode = self._clone_repository(
                issue.repository_clone_url,
                destination,
                clone_strategy=clone_strategy,
                allow_network_clone=allow_network_clone,
                credential_env_var=credential_env_var,
                require_credential=require_credential,
                credential_present=credential_present,
            )
            cloned_from_source = True
        elif issue.local_repository_path:
            self._copy_repository(issue, destination)
            preparation_mode = "local_directory_copy"
        else:
            raise ValueError("Issue must define repository_clone_url or local_repository_path for execution.")

        prepared_branch = self._prepare_git_repository(
            destination,
            branch_name,
            repository_ref=issue.repository_ref,
            cloned_from_source=cloned_from_source,
        )
        provenance = self._build_repository_provenance(
            issue,
            repository_source,
            preparation_mode,
            clone_strategy,
            allow_network_clone,
            credential_env_var,
            require_credential,
            credential_present,
        )
        return destination, prepared_branch, provenance

    def execute_validation(
        self,
        issue: IssueRef,
        workspace: Path,
        branch_name: str,
        repository_source: RepositorySource | None = None,
    ) -> ExecutionResult:
        repository_path, prepared_branch, repository_provenance = self.prepare_repository(
            issue,
            workspace,
            branch_name,
            repository_source=repository_source,
        )
        patch_application = self.patcher.apply(issue, repository_path)
        command = issue.validation_command or "python -m unittest discover -s tests -t ."
        changed_files = list(dict.fromkeys(edit.path for edit in patch_application.edits))
        unified_diff = combine_unified_diffs(patch_application.edits)
        diff_stats = calculate_diff_stats(patch_application.edits)
        command_env = dict(os.environ)
        command_env["PYTHONDONTWRITEBYTECODE"] = "1"

        try:
            completed = subprocess.run(
                command,
                cwd=repository_path,
                shell=True,
                check=False,
                capture_output=True,
                text=True,
                timeout=self.command_timeout_seconds,
                env=command_env,
            )
        except subprocess.TimeoutExpired as exc:
            return ExecutionResult(
                success=False,
                commands=[command],
                validation_summary=f"Validation timed out after {self.command_timeout_seconds} seconds.",
                stdout=exc.stdout or "",
                stderr=exc.stderr or "",
                prepared_repository_path=str(repository_path),
                prepared_branch_name=prepared_branch,
                git_status=self._capture_git_output(repository_path, ["status", "--short"]),
                git_diff_stat=self._capture_git_output(repository_path, ["diff", "--stat"]),
                changed_files=changed_files,
                patch_strategy=patch_application.strategy_name,
                edits=patch_application.edits,
                unified_diff=unified_diff,
                diff_stats=diff_stats,
                repository_provenance=repository_provenance,
            )

        git_status = self._capture_git_output(repository_path, ["status", "--short"])
        git_diff_stat = self._capture_git_output(repository_path, ["diff", "--stat"])
        success = completed.returncode == 0
        git_summary = f" on branch '{prepared_branch}'" if prepared_branch else ""
        prepared_commit = None
        if success and changed_files:
            try:
                prepared_commit = self._prepare_fix_commit(
                    repository_path,
                    issue,
                    patch_application.strategy_name,
                    changed_files,
                    prepared_branch,
                )
            except ValueError as exc:
                return ExecutionResult(
                    success=False,
                    commands=[command],
                    validation_summary=(
                        f"Validation passed with a zero exit code{git_summary} but commit preparation failed: {exc}"
                    ),
                    return_code=completed.returncode,
                    stdout=completed.stdout,
                    stderr=completed.stderr,
                    prepared_repository_path=str(repository_path),
                    prepared_branch_name=prepared_branch,
                    git_status=git_status,
                    git_diff_stat=git_diff_stat,
                    changed_files=changed_files,
                    patch_strategy=patch_application.strategy_name,
                    edits=patch_application.edits,
                    unified_diff=unified_diff,
                    diff_stats=diff_stats,
                    repository_provenance=repository_provenance,
                )

        stats_summary = (
            f"{diff_stats.files_changed} file(s) changed, +{diff_stats.lines_added}/-{diff_stats.lines_removed} lines"
            if diff_stats.files_changed
            else "no file changes"
        )
        summary = (
            f"Patch strategy '{patch_application.strategy_name}' applied{git_summary}, produced {stats_summary}, and validation passed with a zero exit code."
            if success and changed_files and patch_application.strategy_name
            else f"Validation passed with a zero exit code{git_summary}."
            if success
            else f"Validation failed with exit code {completed.returncode}{git_summary} after producing {stats_summary}."
        )
        if prepared_commit is not None:
            summary += f" Prepared commit {prepared_commit.commit_sha[:12]} is ready for handoff."

        return ExecutionResult(
            success=success,
            commands=[command],
            validation_summary=summary,
            return_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            prepared_repository_path=str(repository_path),
            prepared_branch_name=prepared_branch,
            git_status=git_status,
            git_diff_stat=git_diff_stat,
            changed_files=changed_files,
            patch_strategy=patch_application.strategy_name,
            edits=patch_application.edits,
            unified_diff=unified_diff,
            diff_stats=diff_stats,
            repository_provenance=repository_provenance,
            prepared_commit=prepared_commit,
        )

    def publish_prepared_branch(
        self,
        issue: IssueRef,
        repository_path: Path,
        branch_name: str,
        prepared_commit: PreparedCommit,
        repository_source: RepositorySource | None = None,
    ) -> PublicationResult:
        if repository_source is None:
            raise ValueError("Branch publication requires a registered repository source.")
        if not repository_source.allow_branch_push:
            raise ValueError(f"Branch publication is disabled for repository source '{issue.repository}'.")
        if shutil.which("git") is None:
            raise ValueError("Git is required to publish a prepared branch.")
        if not branch_name:
            raise ValueError("Prepared branch name is required before branch publication.")

        remote_url = self._resolve_publication_remote(issue, repository_source)
        credential_env_var, require_credential = self._resolve_publication_credentials(repository_source)
        credential_present = bool(credential_env_var and os.getenv(credential_env_var))
        if require_credential and credential_env_var and not credential_present:
            raise ValueError(f"Missing required publication credential env var '{credential_env_var}'.")

        current_commit = self._capture_git_output(repository_path, ["rev-parse", "HEAD"])
        if current_commit and current_commit != prepared_commit.commit_sha:
            raise ValueError(
                "Prepared commit no longer matches the branch HEAD; rerun execution before publication."
            )

        local_remote = self._resolve_local_filesystem_path(remote_url)
        completed = subprocess.run(
            ["git", "push", "--set-upstream", remote_url, f"HEAD:refs/heads/{branch_name}"],
            cwd=repository_path,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            if local_remote is not None and self._is_git_repository_path(local_remote):
                self._publish_to_local_git_target(repository_path, local_remote, branch_name, prepared_commit.commit_sha)
                push_output = "local filesystem publication fallback"
            else:
                detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git push error"
                raise ValueError(f"Branch publication failed to {remote_url}: {detail}")
        else:
            push_output = "\n".join(
                line for line in [completed.stdout.strip(), completed.stderr.strip()] if line
            )
        provider = repository_source.provider
        return PublicationResult(
            provider=provider,
            remote_url=remote_url,
            remote_branch=branch_name,
            published_commit_sha=prepared_commit.commit_sha,
            push_output=push_output,
            credential_env_var=credential_env_var,
            credential_required=require_credential,
            credential_present=credential_present,
        )

    def _copy_repository(self, issue: IssueRef, destination: Path) -> None:
        source_path = Path(issue.local_repository_path)
        if not source_path.is_absolute():
            source_path = (Path.cwd() / source_path).resolve()
        if not source_path.exists():
            raise FileNotFoundError(f"Local repository path does not exist: {source_path}")

        shutil.copytree(
            source_path,
            destination,
            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache"),
        )

    def _clone_repository(
        self,
        clone_source: str,
        destination: Path,
        *,
        clone_strategy: str,
        allow_network_clone: bool,
        credential_env_var: str | None,
        require_credential: bool,
        credential_present: bool,
    ) -> str:
        local_source = self._resolve_local_clone_source(clone_source)
        strategy = self._normalize_clone_strategy(clone_strategy)

        if require_credential and credential_env_var and not credential_present:
            raise ValueError(f"Missing required credential env var '{credential_env_var}' for repository clone.")

        if strategy == "copy":
            if local_source is None:
                raise ValueError("Clone strategy 'copy' requires a local git repository source.")
            if not (local_source / ".git").exists():
                raise FileNotFoundError(f"Clone strategy 'copy' requires a working-tree git repository source: {local_source}")
            shutil.copytree(
                local_source,
                destination,
                ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache"),
            )
            return "local_git_copy"

        if local_source is not None and strategy == "auto" and (local_source / ".git").exists():
            shutil.copytree(
                local_source,
                destination,
                ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache"),
            )
            return "local_git_copy"

        if local_source is None and not allow_network_clone:
            raise ValueError(f"Network clone is disabled for repository source '{clone_source}'.")

        if shutil.which("git") is None:
            raise ValueError("Git is required to clone a repository source.")

        completed = subprocess.run(
            ["git", "clone", "--quiet", clone_source, str(destination)],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            if local_source is not None and strategy == "git_clone":
                if (local_source / ".git").exists():
                    shutil.copytree(
                        local_source,
                        destination,
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache"),
                    )
                    return "local_git_clone_fallback"
                if self._git_dir_for_repository(local_source) == local_source:
                    self._clone_local_bare_repository(local_source, destination)
                    return "local_bare_clone_fallback"
                raise FileNotFoundError(f"Local clone source is not a git repository: {local_source}")
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git clone error"
            raise ValueError(f"Repository clone failed from {clone_source}: {detail}")
        return "git_clone"

    def _build_repository_provenance(
        self,
        issue: IssueRef,
        repository_source: RepositorySource | None,
        preparation_mode: str,
        clone_strategy: str,
        allow_network_clone: bool,
        credential_env_var: str | None,
        require_credential: bool,
        credential_present: bool,
    ) -> RepositoryProvenance:
        if repository_source is not None:
            if repository_source.repository_clone_url or repository_source.clone_url_template:
                source_kind = "registered_clone_url"
                source_location = issue.repository_clone_url or repository_source.repository_clone_url or repository_source.clone_url_template or ""
            else:
                source_kind = "registered_local_path"
                source_location = repository_source.local_repository_path or ""
            provider = repository_source.provider
        elif issue.repository_clone_url:
            source_kind = "inline_clone_url"
            source_location = issue.repository_clone_url
            provider = "inline"
        else:
            source_kind = "inline_local_path"
            source_location = issue.local_repository_path or ""
            provider = "inline"

        return RepositoryProvenance(
            repository=issue.repository,
            provider=provider,
            source_kind=source_kind,
            source_location=source_location,
            requested_ref=issue.repository_ref,
            preparation_mode=preparation_mode,
            clone_strategy=clone_strategy,
            network_clone_allowed=allow_network_clone,
            credential_env_var=credential_env_var,
            credential_required=require_credential,
            credential_present=credential_present,
        )

    def _resolve_clone_policy(
        self,
        issue: IssueRef,
        repository_source: RepositorySource | None,
    ) -> tuple[str, bool, str | None, bool]:
        if repository_source is not None:
            return (
                self._normalize_clone_strategy(repository_source.clone_strategy),
                repository_source.allow_network_clone,
                repository_source.credential_env_var,
                repository_source.require_credential,
            )
        if issue.repository_clone_url:
            return "auto", True, None, False
        return "copy", False, None, False

    def _resolve_publication_remote(self, issue: IssueRef, repository_source: RepositorySource) -> str:
        remote_url = issue.repository_clone_url or repository_source.repository_clone_url
        if remote_url:
            return remote_url
        if repository_source.local_repository_path:
            local_path = Path(repository_source.local_repository_path)
            if not local_path.is_absolute():
                local_path = (Path.cwd() / local_path).resolve()
            if not local_path.exists():
                raise FileNotFoundError(f"Publication target path does not exist: {local_path}")
            if not self._is_git_repository_path(local_path):
                raise ValueError(f"Publication target is not a git repository: {local_path}")
            return str(local_path)
        raise ValueError(f"Repository source '{issue.repository}' does not define a publication target.")

    def _resolve_publication_credentials(self, repository_source: RepositorySource) -> tuple[str | None, bool]:
        credential_env_var = repository_source.publish_credential_env_var or repository_source.credential_env_var
        require_credential = repository_source.require_publish_credential or repository_source.require_credential
        return credential_env_var, require_credential

    def _normalize_clone_strategy(self, clone_strategy: str | None) -> str:
        strategy = (clone_strategy or "auto").strip().lower()
        if strategy not in CLONE_STRATEGIES:
            allowed = ", ".join(CLONE_STRATEGIES)
            raise ValueError(f"Unsupported clone strategy '{clone_strategy}'. Allowed values: {allowed}.")
        return strategy

    def _resolve_local_clone_source(self, clone_source: str) -> Path | None:
        return self._resolve_local_filesystem_path(clone_source)

    def _resolve_local_filesystem_path(self, location: str) -> Path | None:
        parsed = urlparse(location)
        if parsed.scheme == "file":
            local_path = unquote(parsed.path)
            if local_path.startswith("/") and len(local_path) > 3 and local_path[2] == ":":
                local_path = local_path[1:]
            candidate = Path(local_path)
        else:
            candidate = Path(location)
        if candidate.exists():
            return candidate.resolve()
        return None

    def _is_git_repository_path(self, path: Path) -> bool:
        return self._git_dir_for_repository(path) is not None

    def _git_dir_for_repository(self, path: Path) -> Path | None:
        working_git_dir = path / ".git"
        if working_git_dir.exists():
            return working_git_dir
        if (path / "HEAD").exists() and (path / "objects").exists():
            return path
        return None

    def _publish_to_local_git_target(
        self,
        repository_path: Path,
        target_repository: Path,
        branch_name: str,
        commit_sha: str,
    ) -> None:
        source_git_dir = self._git_dir_for_repository(repository_path)
        target_git_dir = self._git_dir_for_repository(target_repository)
        if source_git_dir is None or target_git_dir is None:
            raise ValueError("Local publication fallback requires git repositories for both source and target.")
        source_objects = source_git_dir / "objects"
        target_objects = target_git_dir / "objects"
        for source_file in source_objects.rglob("*"):
            if not source_file.is_file():
                continue
            relative_path = source_file.relative_to(source_objects)
            target_file = target_objects / relative_path
            if target_file.exists():
                continue
            target_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, target_file)
        ref_path = target_git_dir / "refs" / "heads" / Path(branch_name)
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        ref_path.write_text(commit_sha + "\n", encoding="utf-8")
        published_commit = self._capture_git_dir_output(target_git_dir, ["rev-parse", f"refs/heads/{branch_name}"])
        if published_commit != commit_sha:
            raise ValueError(
                "Local publication fallback published an unexpected commit "
                f"'{published_commit or 'unknown'}' instead of '{commit_sha}'."
            )

    def _clone_local_bare_repository(self, source_repository: Path, destination: Path) -> None:
        git_dir = self._git_dir_for_repository(source_repository)
        if git_dir != source_repository:
            raise ValueError("Local bare clone fallback requires a bare repository source.")
        destination.mkdir(parents=True, exist_ok=True)
        head_ref = (source_repository / "HEAD").read_text(encoding="utf-8").strip()
        branch_name = "main"
        ref_name = "refs/heads/main"
        if head_ref.startswith("ref: "):
            ref_name = head_ref[5:].strip()
            if ref_name.startswith("refs/heads/"):
                branch_name = ref_name[len("refs/heads/"):]
        self._run_git(destination, ["init", "-b", branch_name])
        target_git_dir = destination / ".git"
        shutil.copytree(source_repository / "objects", target_git_dir / "objects", dirs_exist_ok=True)
        head_sha = self._capture_git_dir_output(source_repository, ["rev-parse", "HEAD"])
        if not head_sha:
            raise ValueError("Unable to resolve HEAD for bare repository clone fallback.")
        ref_path = target_git_dir / Path(ref_name)
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        ref_path.write_text(head_sha + "\n", encoding="utf-8")
        self._run_git(destination, ["checkout", branch_name])

    def _prepare_git_repository(
        self,
        repository_path: Path,
        branch_name: str,
        repository_ref: str | None = None,
        cloned_from_source: bool = False,
    ) -> str | None:
        if shutil.which("git") is None:
            return None

        if not (repository_path / ".git").exists():
            self._ensure_local_gitignore(repository_path)
            self._run_git(repository_path, ["init", "-b", "main"])
            self._run_git(repository_path, ["config", "user.name", DEFAULT_GIT_USER_NAME])
            self._run_git(repository_path, ["config", "user.email", DEFAULT_GIT_USER_EMAIL])
            self._run_git(repository_path, ["add", "."])
            self._run_git(repository_path, ["commit", "-m", "FixFlow baseline"])
        else:
            self._run_git(repository_path, ["config", "user.name", DEFAULT_GIT_USER_NAME])
            self._run_git(repository_path, ["config", "user.email", DEFAULT_GIT_USER_EMAIL])

        if repository_ref:
            self._run_git(repository_path, ["checkout", repository_ref])
        elif cloned_from_source:
            self._run_git(repository_path, ["checkout", "HEAD"])

        self._run_git(repository_path, ["checkout", "-B", branch_name])
        return branch_name

    def _prepare_fix_commit(
        self,
        repository_path: Path,
        issue: IssueRef,
        patch_strategy: str | None,
        changed_files: list[str],
        branch_name: str | None,
    ) -> PreparedCommit | None:
        if shutil.which("git") is None or branch_name is None:
            return None

        self._run_git(repository_path, ["add", "--all"])
        if not self._has_staged_changes(repository_path):
            return None

        message = self._build_commit_message(issue, patch_strategy, changed_files)
        self._run_git(repository_path, ["commit", "-m", message])
        commit_sha = self._capture_git_output(repository_path, ["rev-parse", "HEAD"])
        if not commit_sha:
            raise ValueError("Unable to resolve HEAD after preparing the FixFlow commit.")
        return PreparedCommit(
            commit_sha=commit_sha,
            message=message,
            author_name=DEFAULT_GIT_USER_NAME,
            author_email=DEFAULT_GIT_USER_EMAIL,
            post_commit_git_status=self._capture_git_output(repository_path, ["status", "--short"]),
        )

    def _has_staged_changes(self, repository_path: Path) -> bool:
        completed = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=repository_path,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode == 0:
            return False
        if completed.returncode == 1:
            return True
        detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git diff error"
        raise ValueError(f"Unable to inspect staged changes before commit: {detail}")

    def _build_commit_message(
        self,
        issue: IssueRef,
        patch_strategy: str | None,
        changed_files: list[str],
    ) -> str:
        message = f"fixflow: resolve {issue.external_id}"
        if patch_strategy:
            message += f" via {patch_strategy}"
        if len(changed_files) == 1:
            message += f" ({changed_files[0]})"
        else:
            message += f" ({len(changed_files)} files)"
        return message

    def _ensure_local_gitignore(self, repository_path: Path) -> None:
        gitignore_path = repository_path / ".gitignore"
        if gitignore_path.exists():
            existing = gitignore_path.read_text(encoding="utf-8")
            required_lines = ["__pycache__/", ".pytest_cache/", ".ruff_cache/"]
            missing = [line for line in required_lines if line not in existing]
            if not missing:
                return
            content = existing.rstrip() + "\n" + "\n".join(missing) + "\n"
        else:
            content = "__pycache__/\n.pytest_cache/\n.ruff_cache/\n"
        gitignore_path.write_text(content, encoding="utf-8")

    def _capture_git_output(self, repository_path: Path, args: list[str]) -> str:
        if shutil.which("git") is None:
            return ""
        completed = subprocess.run(
            ["git", *args],
            cwd=repository_path,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            return ""
        return completed.stdout.strip()

    def _capture_git_dir_output(self, git_dir: Path, args: list[str]) -> str:
        if shutil.which("git") is None:
            return ""
        completed = subprocess.run(
            ["git", f"--git-dir={git_dir}", *args],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            return ""
        return completed.stdout.strip()

    def _run_git(self, repository_path: Path, args: list[str]) -> None:
        completed = subprocess.run(
            ["git", *args],
            cwd=repository_path,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git error"
            raise ValueError(f"Git repository preparation failed: {' '.join(args)}: {detail}")


