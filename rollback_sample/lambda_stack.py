import os
import shutil
import subprocess
from pathlib import Path

import jsii
from aws_cdk import (
    BundlingOptions,
    CfnOutput,
    DockerImage,
    Duration,
    ILocalBundling,
    RemovalPolicy,
    Stack,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
)
from constructs import Construct

FUNCTIONS_DIR = Path(__file__).resolve().parent.parent / "functions"
FUNCTION_NAME = "rollback-sample"
ALIAS_NAME = "prod"


@jsii.implements(ILocalBundling)
class GoLocalBundling:
    """手元(またはCI)のGoで、Lambda用の実行ファイル bootstrap を作る。"""

    def __init__(self, source_dir: Path) -> None:
        self._source_dir = source_dir

    def try_bundle(self, output_dir: str, *_args, **_kwargs) -> bool:
        if shutil.which("go") is None:
            raise RuntimeError("v2のビルドにはGoが必要。インストールしてから再実行する。")
        subprocess.run(
            [
                "go", "build", "-trimpath", "-buildvcs=false",
                "-tags", "lambda.norpc", "-ldflags", "-s -w",
                "-o", str(Path(output_dir) / "bootstrap"), ".",
            ],
            cwd=self._source_dir,
            env={**os.environ, "GOOS": "linux", "GOARCH": "arm64", "CGO_ENABLED": "0"},
            check=True,
        )
        return True


def _release_settings(release: str) -> dict:
    """版ごとに違うのは、ランタイム・ハンドラー・コードの3つだけ。"""
    if release == "v1":
        return {
            "runtime": lambda_.Runtime.PYTHON_3_14,
            "handler": "handler.handler",
            "code": lambda_.Code.from_asset(
                str(FUNCTIONS_DIR / "v1_python"), exclude=["__pycache__"]
            ),
        }
    if release == "v2":
        source_dir = FUNCTIONS_DIR / "v2_go"
        return {
            "runtime": lambda_.Runtime.PROVIDED_AL2023,
            "handler": "bootstrap",
            "code": lambda_.Code.from_asset(
                str(source_dir),
                exclude=["*_test.go"],
                bundling=BundlingOptions(
                    # imageは必須項目なので指定しているが、上のローカルビルドを使うため起動しない。
                    image=DockerImage.from_registry("golang"),
                    local=GoLocalBundling(source_dir),
                ),
            ),
        }
    raise ValueError(f'ACTIVE_RELEASE は "v1" か "v2" にする(現在: {release!r})')


class LambdaRollbackStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, *, release: str) -> None:
        super().__init__(scope, construct_id)

        log_group = logs.LogGroup(
            self,
            "Logs",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # 自動生成のロールは全ロググループに書けるため、専用のロールを作り、
        # このロググループへの書き込みだけを許可する。
        role = iam.Role(
            self,
            "FunctionRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
        )
        log_group.grant_write(role)

        function = lambda_.Function(
            self,
            "Function",
            function_name=FUNCTION_NAME,
            architecture=lambda_.Architecture.ARM_64,
            memory_size=128,
            timeout=Duration.seconds(10),
            role=role,
            log_group=log_group,
            current_version_options=lambda_.VersionOptions(
                # 旧版を消さずに残す。これがないと、切り戻し先がなくなる。
                removal_policy=RemovalPolicy.RETAIN,
            ),
            **_release_settings(release),
        )

        # 呼び出し元は、関数そのものではなくこのエイリアスを呼ぶ。
        function.add_alias(ALIAS_NAME)

        CfnOutput(self, "FunctionName", value=function.function_name)
        CfnOutput(self, "AliasName", value=ALIAS_NAME)
