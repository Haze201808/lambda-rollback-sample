#!/usr/bin/env python3
import aws_cdk as cdk

from rollback_sample.github_oidc_stack import GitHubOidcStack, GitHubRepository
from rollback_sample.lambda_stack import LambdaRollbackStack
from rollback_sample.release import ACTIVE_RELEASE

app = cdk.App()

LambdaRollbackStack(app, "RollbackSample", release=ACTIVE_RELEASE)

# GitHub Actions用の権限は、リポジトリ情報を -c で渡したときだけ定義する(手順3で使う)。
repository = GitHubRepository.from_context(app.node)
if repository is not None:
    GitHubOidcStack(
        app,
        "RollbackSampleGitHubOidc",
        repository=repository,
        use_existing_provider=app.node.try_get_context("use_existing_oidc_provider")
        == "true",
    )

app.synth()
