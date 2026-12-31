import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from rollback_sample.github_oidc_stack import GitHubOidcStack, GitHubRepository
from rollback_sample.lambda_stack import LambdaRollbackStack


def synth(release):
    stack = LambdaRollbackStack(cdk.App(), "Test", release=release)
    return Template.from_stack(stack)


def version_ids(template):
    return set(template.find_resources("AWS::Lambda::Version"))


@pytest.mark.parametrize(
    ("release", "runtime"), [("v1", "python3.14"), ("v2", "provided.al2023")]
)
def test_runtime_and_retained_version(release, runtime):
    template = synth(release)
    template.has_resource_properties("AWS::Lambda::Function", {"Runtime": runtime})
    template.has_resource("AWS::Lambda::Version", {"DeletionPolicy": "Retain"})
    template.has_resource_properties("AWS::Lambda::Alias", {"Name": "prod"})


def test_switching_release_publishes_new_version_of_same_function():
    v1, v2 = synth("v1"), synth("v2")
    assert version_ids(v1) != version_ids(v2)
    assert set(v1.find_resources("AWS::Lambda::Function")) == set(
        v2.find_resources("AWS::Lambda::Function")
    )


def test_unknown_release_is_rejected():
    with pytest.raises(ValueError):
        synth("v3")


def test_github_role_trusts_only_main_of_one_repository():
    repository = GitHubRepository("example", "123", "sample", "456")
    stack = GitHubOidcStack(
        cdk.App(), "Oidc", repository=repository, use_existing_provider=False
    )
    Template.from_stack(stack).has_resource_properties(
        "AWS::IAM::Role",
        {
            "AssumeRolePolicyDocument": {
                "Statement": [
                    Match.object_like(
                        {
                            "Action": "sts:AssumeRoleWithWebIdentity",
                            "Condition": {
                                "StringEquals": {
                                    "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
                                    "token.actions.githubusercontent.com:sub": "repo:example@123/sample@456:ref:refs/heads/main",
                                }
                            },
                        }
                    )
                ]
            }
        },
    )


@pytest.mark.parametrize(
    "values",
    [("*", "1", "r", "2"), ("o", "x", "r", "2"), ("o", "1", "r*", "2"), ("o", "1", "r", "*")],
)
def test_repository_values_are_validated(values):
    with pytest.raises(ValueError):
        GitHubRepository(*values)
