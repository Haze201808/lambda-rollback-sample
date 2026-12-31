"""GitHub Actionsが、アクセスキーなしで cdk deploy するための権限。"""

import re
from dataclasses import dataclass

from aws_cdk import Aws, CfnOutput, DefaultStackSynthesizer, Duration, Stack
from aws_cdk import aws_iam as iam
from constructs import Construct, Node

OIDC_HOST = "token.actions.githubusercontent.com"
DEPLOY_BRANCH = "main"


@dataclass(frozen=True)
class GitHubRepository:
    owner: str
    owner_id: str
    name: str
    repo_id: str

    def __post_init__(self) -> None:
        # ワイルドカードなどが混ざると、他人のリポジトリにも権限を渡しかねないため検証する。
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", self.owner):
            raise ValueError(f"github_owner が不正: {self.owner!r}")
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", self.name):
            raise ValueError(f"github_repo が不正: {self.name!r}")
        for key, value in (
            ("github_owner_id", self.owner_id),
            ("github_repo_id", self.repo_id),
        ):
            if not re.fullmatch(r"[0-9]+", value):
                raise ValueError(f"{key} は数字で指定する: {value!r}")

    @classmethod
    def from_context(cls, node: Node) -> "GitHubRepository | None":
        keys = ("github_owner", "github_owner_id", "github_repo", "github_repo_id")
        values = {key: node.try_get_context(key) for key in keys}
        if not any(values.values()):
            return None
        missing = [key for key, value in values.items() if not value]
        if missing:
            raise ValueError(f"-c で次の値も指定する: {', '.join(missing)}")
        return cls(
            owner=str(values["github_owner"]),
            owner_id=str(values["github_owner_id"]),
            name=str(values["github_repo"]),
            repo_id=str(values["github_repo_id"]),
        )

    @property
    def subject(self) -> str:
        # 2026-07-15より後に作られたリポジトリの形式(所有者とリポジトリのIDが入る)。
        # それ以前のリポジトリは、既定では "repo:所有者/リポジトリ:ref:..." なので一致しない。
        return (
            f"repo:{self.owner}@{self.owner_id}/{self.name}@{self.repo_id}"
            f":ref:refs/heads/{DEPLOY_BRANCH}"
        )


class GitHubOidcStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        repository: GitHubRepository,
        use_existing_provider: bool,
    ) -> None:
        super().__init__(scope, construct_id)

        # 同じURLのプロバイダーは、AWSアカウントに1つしか作れない。
        if use_existing_provider:
            provider_arn = (
                f"arn:aws:iam::{Aws.ACCOUNT_ID}:oidc-provider/{OIDC_HOST}"
            )
        else:
            provider_arn = iam.OidcProviderNative(
                self,
                "GitHubProvider",
                url=f"https://{OIDC_HOST}",
                client_ids=["sts.amazonaws.com"],
            ).oidc_provider_arn

        role = iam.Role(
            self,
            "DeployRole",
            description="GitHub Actions (main branch only) runs cdk deploy",
            max_session_duration=Duration.hours(1),
            assumed_by=iam.WebIdentityPrincipal(
                provider_arn,
                conditions={
                    "StringEquals": {
                        f"{OIDC_HOST}:aud": "sts.amazonaws.com",
                        f"{OIDC_HOST}:sub": repository.subject,
                    }
                },
            ),
        )

        # 直接許可するのは、cdk bootstrapが作った2つのロールの引き受けだけ。
        # セキュリティ上の注意: 標準のbootstrapでは、その先のCloudFormation実行ロールが
        # AdministratorAccessを持つ。つまりmainに入ったコードは、実質的に管理者権限で
        # デプロイされる。検証専用アカウントで使い、mainへ書き込める人を絞ること。
        qualifier = DefaultStackSynthesizer.DEFAULT_QUALIFIER
        role.add_to_policy(
            iam.PolicyStatement(
                actions=["sts:AssumeRole"],
                resources=[
                    f"arn:aws:iam::{Aws.ACCOUNT_ID}:role/"
                    f"cdk-{qualifier}-{kind}-role-{Aws.ACCOUNT_ID}-{Aws.REGION}"
                    for kind in ("deploy", "file-publishing")
                ],
            )
        )

        CfnOutput(self, "DeployRoleArn", value=role.role_arn)
