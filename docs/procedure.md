# 検証手順

背景と結果は[README](../README.md)にまとめている。ここでは、同じ検証を再現する手順を示す。

| 手順 | 戻し方 | わかること |
|---|---|---|
| 1 | エイリアスを旧版へ向け直す | コマンド1つで止血できる |
| 2 | `git revert`して手元から`cdk deploy` | コードを戻してデプロイし直す流れ |
| 3 | GitHubのRevertボタン | GitHub Actionsが2を代わりに実行してくれる |

**手順1と2だけで完結する。** GitHubにつなぐのは手順3だけなので、つなげられるか未確認でも先に始められる。

## 構成

同じLambda関数`rollback-sample`の中身を、v1(Python)からv2(Go)へ入れ替える。名前を渡すとあいさつを返すだけの関数である。

| | v1 | v2 |
|---|---|---|
| ランタイム | `python3.14` | `provided.al2023`(Go) |
| `haze` | 成功 | 成功 |
| `さいとうたろう`(7文字) | 成功 | **エラー(わざと残した不具合)** |

原因は、Pythonの`len()`が文字数を、Goの`len()`がバイト数を返す違いである。v2のテストは英字しか試していないため、テストもデプロイも成功する。

どちらを出すかは`rollback_sample/release.py`の1行で決まる。実際の開発ではコードを書き換えるが、ここでは差分を見やすくするため両方を置いている。

```text
呼び出し元 → エイリアス prod → 版1 (v1: Python)
                      └(向け先を変える)→ 版2 (v2: Go)
```

版にはコードだけでなくランタイムやハンドラーも固定される。そのためPythonとGoをまたいでも、エイリアスの向け先を変えるだけで戻せる。

## 準備

**検証用のAWSアカウント(個人用、または会社のsandbox)で行う。** 本番と同居するアカウントでは行わない。共用のsandboxでは、`cdk bootstrap`が済んでいるか、`rollback-sample`という関数がすでにないかを先に確かめる。必要なものは、AWS CLI v2(ログイン済み)、Python 3.10以上、Node.js 22以上、Go 1.26以上、Git。手順3ではGitHub CLI(`gh`)も使う。コマンドは、特に断りがなければリポジトリの一番上のフォルダで実行し、macOS / Linux / WSLのシェルを前提とする。

### ルートユーザーは使わない

ルートユーザーは権限を絞れず、請求を含むすべてを操作できるため、普段の作業には使わない。CDKの点でも都合が悪い。`cdk deploy`は専用のロールに切り替えて動くが、ルートユーザーはロールに切り替えられない。

個人アカウントに作業用ユーザーがまだない場合は、次のように用意する。

1. ルートユーザーでコンソールに入り、MFAを設定する。ルートのアクセスキーがあれば、使っている処理がないことを確かめて削除する。
2. IAMで作業用ユーザーを1つ作り、コンソールへのサインインを許可する。**アクセスキーは作らない。**
3. そのユーザーに`AdministratorAccess`と`SignInLocalDevelopmentAccess`を付け、MFAを設定する。
4. ルートからサインアウトし、作業用ユーザーで入り直す。以降ルートは使わない。
5. 手元で`aws login`を実行し、ブラウザで作業用ユーザーを選ぶ。一時的な認証情報が使われるため、キーを保存せずに済む(AWS CLI 2.32.0以上)。

> **権限についての注意:** `cdk bootstrap`とロールの作成に広い権限が要るため、個人の検証用アカウントに限って`AdministratorAccess`を使う。最小権限ではない。チームで使うアカウントでは、IAM Identity Centerで人ごとに権限を分ける。

### 接続先を確かめて準備する

```bash
# 接続先が検証用アカウントか、必ず確認する。
# Arnの末尾が :root なら、ルートユーザーなので中止する
aws sts get-caller-identity
aws configure get region

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
npm ci

git init -b main
# 公開しても本物のメールアドレスが残らないようにする。
# 自分のnoreplyアドレスは https://github.com/settings/emails で確認する
git config user.email "数字+ユーザー名@users.noreply.github.com"
git add . && git commit -m "v1を追加"

# そのアカウントとリージョンでCDKを使うのが初めてのときだけ
npx cdk bootstrap
```

GitHubの画面で行う編集やマージにも、メールアドレスが記録される。同じ設定ページで**Keep my email addresses private**を有効にしておく。

## 手順1: 手元だけで試す

### 1-1. v1を出す

```bash
npx cdk deploy RollbackSample

aws lambda invoke --function-name rollback-sample --qualifier prod \
  --cli-binary-format raw-in-base64-out \
  --payload '{"name":"さいとうたろう"}' result.json && cat result.json
```

`"release": "v1 (Python)"`が返る。`lambda_version`が版番号である。以降「呼び出す」とあれば、この`aws lambda invoke`を指す。

### 1-2. v2を出す

`rollback_sample/release.py`を`ACTIVE_RELEASE = "v2"`に変え、コミットしてデプロイする。

```bash
git commit -am "v2(Go)に切り替え"
npx cdk deploy RollbackSample
```

デプロイは成功する。`haze`で呼び出すと`v2 (Go)`が返るが、`さいとうたろう`では`FunctionError`が出る。これが今回の不具合である。

### 1-3. エイリアスを戻す

```bash
# 今の向け先と、残っている版を確認する
aws lambda get-alias --function-name rollback-sample --name prod
aws lambda list-versions-by-function --function-name rollback-sample \
  --query 'Versions[].[Version,Runtime,LastModified]' --output table

# python3.14 の版番号を指定する(下は1の場合)
time aws lambda update-alias --function-name rollback-sample --name prod --function-version 1
```

`time`の`real`(zshでは`total`)が、切り戻しにかかった時間である。READMEの検証結果に記録する。

もう一度`さいとうたろう`で呼び出すと、v1の返事に戻る。`cdk deploy`はしていない。

版番号は、関数を作り直しても使い回されない。2回目以降に試すときは1から始まらないので、必ず一覧で確かめる。

## 手順2: Gitで戻す

手順1の後、AWSはv1を返すが、Git上のコードはv2のままである。このずれを直す。

```bash
git revert --no-edit HEAD
time npx cdk deploy RollbackSample
```

呼び出すと`v1 (Python)`が返り、`lambda_version`は**1ではなく新しい番号**(通常は3)になる。過去の版に戻るのではなく、v1と同じ内容を新しい版として出し直すためである。

> **この後始末を忘れると**、次に関数を変更してデプロイしたとき、不具合のあるv2を土台にした版が`prod`に出る。また、変更なしで`cdk deploy`しても、CloudFormationは手動の変更に気づかないため、エイリアスの向け先は直らない。

## 手順3: GitHubに任せる

`.github/workflows/deploy.yml`が次のように動く。

```text
プルリクエストを作る → テストだけ実行
mainにマージする     → テスト → cdk deploy RollbackSample
```

会社のGitHubやsandboxで行う場合は、始める前に次の3点を管理者か社内ルールで確かめる。どれかが不可なら、手順2までで止めてよい。

- そのリポジトリでGitHub Actionsを使ってよいか(外部のActionを含む)
- sandboxにIAMロールとOIDCプロバイダーを作ってよいか。プロバイダーがすでにあれば、作らずに使う
- GitHubからsandboxへ自動デプロイしてよいか

この手順はgithub.comが前提である。自社サーバーで動くGitHub Enterprise Serverでは、OIDCの接続先と`sub`の形式が異なるため、このままでは動かない。

### 3-1. GitHubとAWSをつなぐ(最初の1回だけ)

アクセスキーはGitHubに保存しない。代わりにOIDCを使い、「このリポジトリのmainブランチ」にだけ一時的な権限を渡す。

```bash
# 空の非公開リポジトリを作る。まだpushしない
gh repo create lambda-rollback-sample --private
OWNER=$(gh api user --jq .login)
OWNER_ID=$(gh api "repos/$OWNER/lambda-rollback-sample" --jq .owner.id)
REPO_ID=$(gh api "repos/$OWNER/lambda-rollback-sample" --jq .id)

# デプロイ用のロールを作る
npx cdk deploy RollbackSampleGitHubOidc \
  -c github_owner="$OWNER" -c github_owner_id="$OWNER_ID" \
  -c github_repo=lambda-rollback-sample -c github_repo_id="$REPO_ID"
```

GitHub用のOIDCプロバイダーがすでにあるアカウントでは作成に失敗する。その場合は`-c use_existing_oidc_provider=true`を足す。

出力された`DeployRoleArn`とリージョンを登録し、pushする。ARNは認証情報ではないが、AWSアカウントIDを含む。公開後のログに出さないため、Secretsに置く。

```bash
gh secret set AWS_ROLE_ARN --repo "$OWNER/lambda-rollback-sample"  # 入力を求められたらDeployRoleArnを貼る
gh variable set AWS_REGION --repo "$OWNER/lambda-rollback-sample" --body "ap-northeast-1"  # デプロイ先に合わせる

git remote add origin "https://github.com/$OWNER/lambda-rollback-sample.git"
git push -u origin main
```

リポジトリのActionsタブで`deploy`が成功することを確かめる。ログを開き、アカウントIDが`***`になっていることも確かめる。

### 3-2. v2をGitHubから出す

1. GitHub上で`rollback_sample/release.py`を開き、鉛筆アイコンから`"v2"`に変える。
2. 新しいブランチを作る方を選んでコミットし、プルリクエストを作る。
3. テストが成功したらマージする。
4. Actionsタブで`deploy`の完了を待ち、`さいとうたろう`で呼び出す。エラーになる。

### 3-3. Revertボタンで戻す

1. 急ぐ想定で、先に手順1-3と同じくエイリアスを戻す。
2. マージ済みのプルリクエストを開き、**Revert**を押してプルリクエストを作る。
3. できた打ち消し用のプルリクエストをマージする。
4. `deploy`の完了後に呼び出すと、`v1 (Python)`が新しい版番号で返る。

プルリクエストを作った時刻(`created_at`)と、`deploy`が終わった時刻(`updatedAt`)の差をREADMEに記録する。どちらもUTCである。

```bash
# 末尾の番号は、Revertで作ったプルリクエストの番号に合わせる
gh api "repos/$OWNER/lambda-rollback-sample/pulls/2" --jq '.created_at, .merged_at'
gh run list --repo "$OWNER/lambda-rollback-sample" --workflow deploy.yml --limit 1 --json createdAt,updatedAt,conclusion
```

## 公開する前に確かめる

公開すると、過去のコミットとGitHub Actionsのログも誰でも見られる。切り替える前に、次をすべて確かめる。

```bash
# コミットに残る名前とメールアドレス。GitHub発行のnoreply以外が出たら公開しない
git pull
git log --all --format='%an <%ae>%n%cn <%ce>' | sort -u

# 12桁の数字(アカウントIDの可能性)が履歴にないか。何も出なければよい
git log --all -p | grep -nwE '[0-9]{12}'

# GitHub Actionsの全ログにアカウントIDがないか。0ならよい
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
for id in $(gh run list --repo "$OWNER/lambda-rollback-sample" --limit 50 --json databaseId --jq '.[].databaseId'); do
  gh run view "$id" --repo "$OWNER/lambda-rollback-sample" --log
done | grep -c "$ACCOUNT_ID"
```

- [ ] スクリーンショットに、アカウントID、メールアドレス、ほかのリソース名が写っていない
- [ ] 会社名や社内の構成に触れていない
- [ ] READMEの「未計測」「未記入」をすべて埋めたか、消した
- [ ] 自動デプロイの停止とAWS側の片付けが済んでいる(下の「片付け」)

問題が見つかったら、消すコミットを足しても履歴には残る。公開せず、履歴を作り直した新しいリポジトリにする。

確認後、リポジトリのSettings → General → Danger Zoneから公開に切り替える。

## 片付け

先に自動デプロイを止める。止めずに消すと、次にmainへpushしたときにデプロイが動く。

```bash
# 手順3まで進めた場合
gh workflow disable deploy.yml --repo "$OWNER/lambda-rollback-sample"

npx cdk destroy RollbackSample
# 手順3まで進めた場合
npx cdk destroy RollbackSampleGitHubOidc \
  -c github_owner="$OWNER" -c github_owner_id="$OWNER_ID" \
  -c github_repo=lambda-rollback-sample -c github_repo_id="$REPO_ID"
```

- 再び試すときは、`gh workflow enable deploy.yml`で自動デプロイを戻す。
- `-c use_existing_oidc_provider=true`で既存のOIDCプロバイダーを使った場合は、2つ目の`destroy`にも付ける。プロバイダーは消えない。
- 残した旧版も、関数を消すと一緒に消える。
- この手順で作ったOIDCプロバイダーをほかの用途でも使い始めていたら、2つ目は実行しない。使っている側が認証できなくなる。
- GitHubのリポジトリと、`cdk bootstrap`で作られた`CDKToolkit`スタックは残る。

## うまくいかないとき

| 症状 | 確認すること |
|---|---|
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | 2026年7月15日以前に作ったリポジトリは、既定ではOIDCの`sub`の形式が異なる。新しく作ったリポジトリで試す |
| `v2のビルドにはGoが必要` | `go version`が動くか |
| 呼び出しても版が変わらない | `--qualifier prod`を付けているか |

## セキュリティ上の注意

- **mainに入ったコードは、実質的に管理者権限でデプロイされる。** GitHub用のロール自体はCDKのロールを引き受けることしかできないが、標準の`cdk bootstrap`は、その先のCloudFormation実行ロールに`AdministratorAccess`を付ける。本番では`cdk bootstrap --cloudformation-execution-policies`で絞り、mainへの直接pushも禁止する。
- 他人が公開リポジトリをフォークしてプルリクエストを出しても、動くのはテストだけで、AWSの権限は渡らない。mainへ書き込める人は自分だけにしておく。
- 自動デプロイでは`--require-approval never`のため、IAMの変更も確認なしで通る。プルリクエストで差分を確認する。
- 手動の切り戻しに必要な権限は、対象の関数への`lambda:GetAlias`、`lambda:ListVersionsByFunction`、`lambda:UpdateAlias`の3つである。
- この関数にはURLやAPI Gatewayを付けていないため、インターネットには公開されない。

## 参考

- [ルートユーザーのベストプラクティス](https://docs.aws.amazon.com/IAM/latest/UserGuide/root-user-best-practices.html)
- [ルートユーザーはロールに切り替えられない](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_permissions-to-switch.html)
- [`aws login`に必要な権限](https://docs.aws.amazon.com/signin/latest/userguide/security-iam-awsmanpol.html)
- [Lambdaの版に固定されるもの](https://docs.aws.amazon.com/lambda/latest/dg/configuration-versions.html)
- [PublishVersion](https://docs.aws.amazon.com/lambda/latest/api/API_PublishVersion.html)
- [Lambdaのランタイム一覧](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html)
- [CDKのLambdaライブラリ](https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_lambda-readme.html)
- [GitHubのOIDCリファレンス](https://docs.github.com/actions/reference/openid-connect-reference)
- [Lambdaの料金](https://aws.amazon.com/lambda/pricing/)
