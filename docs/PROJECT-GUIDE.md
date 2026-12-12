# IT317E DevOps Engineering (ESE) — Complete Project Report & Team Study Guide

> **Use Case:** UC06 — Serverless REST API with Canary Releases (Unit 2 & 3 | CO2, CO3)  
> **Team:** Akshit Bhandula (`202401100600018`) · Ankit Jaiswal (`202401100600028`) · Aditya Gautam (`202401100600009`)  
> **AWS Region:** `ap-south-1` (Mumbai) | **Estimated Cost:** `$0.00 / month` (Free Tier)

This guide explains the **entire project in simple, plain English** so all three team members clearly understand **why** we built it, **how** every AWS service works together, **where** each rubric mark comes from, and **what** each person should demonstrate and explain during the Viva.

---

## 1. What This Project Actually Does (The 30-Second Story)

Imagine a college **Student Feedback Portal** where students rate courses (`1–5` stars) and submit comments, and faculty/admins view or manage that feedback.

- **The Problem:** If developers push a buggy update directly to **100% of users**, the whole website crashes for everyone until someone notices and fixes it manually.
- **Our Solution (Canary Release):** Like a canary bird in a coal mine warning workers early, AWS automatically sends every new update (`v2.0.0`) to **only 10% of traffic for 5 minutes** while **90% of students safely stay on the stable version (`v1.0.0`)**.
- **Self-Healing Protection:** If the 10% Canary throws even **1 error** in 60 seconds, **Amazon CloudWatch** trips an alarm, **AWS CodeDeploy** automatically aborts `v2.0.0` and routes **100% traffic back to `v1.0.0`**, and **Amazon SNS** emails an alert — all with zero manual intervention and zero downtime for the 90%.

---

## 2. Visual Architecture & How Traffic Flows

![UC06 Architecture Diagram](architecture-diagram.png)

*(Vector source: [architecture-diagram.svg](architecture-diagram.svg))*

### Flow Step-by-Step (Follow Numbers 1 → 8)
1. **Developer Push:** A teammate pushes code to GitHub (`feat/*` → `main`).
2. **Automated CI & DevSecOps Gates ([ci-cd.yml](../.github/workflows/ci-cd.yml)):** GitHub Actions checks:
   - `cfn-lint` (validates CloudFormation/SAM YAML templates)
   - `bandit` (scans Python code for security vulnerabilities)
   - `pip-audit` (checks Python dependencies for known CVEs)
   - `pytest` (runs all 7 automated unit tests)
   - `sam validate --lint` & `sam build`
3. **Keyless AWS Login (OIDC):** GitHub Actions assumes `it317e-feedback-api-dev-gha-role` via **IAM OpenID Connect (OIDC)** using a temporary token (**zero static AWS keys stored in GitHub**), runs `sam package`, and uploads `deploy-package.zip` to our encrypted, versioned S3 artifact bucket.
4. **CD Trigger (`pipeline.yaml`):** **AWS CodePipeline** (`it317e-feedback-api-dev-pipeline`) detects the new S3 ZIP and invokes **AWS CloudFormation** (`CREATE_UPDATE`).
5. **Immutable Lambda Version + Canary Shift (`template.yaml`):** CloudFormation publishes a new numbered Lambda snapshot (e.g., Version `7`) and triggers **AWS CodeDeploy** (`Canary10Percent5Minutes`) on the Lambda **`live`** alias:
   - **First 5 minutes:** `90%` traffic → stable `v1`, `10%` traffic → new `v2`.
   - **After 5 minutes with `0` errors:** Traffic shifts to `100%` `v2`.
6. **Runtime API Flow:** Clients (our web UI [frontend/index.html](../frontend/index.html) or Postman) send HTTPS requests to **Amazon API Gateway** → **Lambda `live` Alias** → **Amazon DynamoDB** (`FeedbackTable` + `CourseIndex` GSI) & **SSM Parameter Store** (`Config` String + KMS-encrypted `SecureString` admin key for `DELETE`).
7. **Monitoring & Failure Detection:** Lambda writes structured JSON logs to **CloudWatch Logs** (`7-day` retention) and publishes metrics to our **4-widget CloudWatch Dashboard** (`it317e-feedback-api-dev-observability`).
8. **Auto-Rollback & Email Alert:** If `LambdaErrorsAlarm` detects `Errors >= 1` within 60 seconds, CodeDeploy **immediately stops the rollout**, restores `100%` traffic to `v1`, CloudFormation reports `UPDATE_ROLLBACK_COMPLETE`, and **Amazon SNS** sends an alert email (and later an `OK` recovery email).

### Why AWS-Managed Multi-AZ Instead of a Custom VPC? (Common Viva Question!)
In `ESE_UseCases.xlsx` Criterion 1 & 2, faculty ask about **AZs, subnets, and networking**.  
- **API Gateway, AWS Lambda, and DynamoDB** already run across **multiple Availability Zones (`AZ-a / AZ-b / AZ-c`) inside AWS-managed VPCs** by default.
- Attaching Lambda to a custom VPC when we have **no EC2 or private RDS database** gives zero extra isolation while adding **cold-start ENI delay** and requiring a **NAT Gateway (~$32+/month)** that violates AWS Free Tier cost hygiene.
- Instead, network & boundary security is enforced using **HTTPS/TLS 1.2+ endpoints**, **API Gateway CORS/method boundaries**, **S3 TLS-only + SSE-AES256 bucket policies**, **DynamoDB encryption at rest**, and **least-privilege IAM execution roles**.

---

## 3. Evaluation Rubric Audit (All 9 Criteria — 70 Marks)

| # | Criterion (Max) | How Our Project Meets the "Excellent" Band | Exact File / AWS Proof |
|---|---|---|---|
| 1 | **Architecture Design (8)** | Clear problem statement, visual diagram showing Multi-AZ managed subnets & data flow, Well-Architected justification, and HA/cost trade-offs. | [architecture-diagram.png](architecture-diagram.png), [README.md](../README.md) |
| 2 | **AWS Services (12)** | API Gateway, Lambda, DynamoDB (+ `CourseIndex` GSI), CloudFormation/SAM, CodePipeline, CodeDeploy, CloudWatch, SNS, IAM, S3, SSM Parameter Store & KMS all integrated live. | Live account `373220260801` (`ap-south-1`) |
| 3 | **IaC & Automation (10)** | **100% IaC** — zero console-only infra. Parameterised `dev`/`prod` parity via `samconfig.toml`, modular `template.yaml` + `pipeline.yaml`, repeatable create & destroy. | [infra/app/template.yaml](../infra/app/template.yaml), [infra/pipeline/pipeline.yaml](../infra/pipeline/pipeline.yaml), [samconfig.toml](../samconfig.toml) |
| 4 | **CI/CD & Strategy (10)** | Push-triggered CI/CD (`cfn-lint`, `bandit`, `pip-audit`, `pytest`, `sam package`) → versioned S3 → CodePipeline → CodeDeploy `Canary10Percent5Minutes` + live auto-rollback proven (`d-AT79MPF6M`). | [.github/workflows/ci-cd.yml](../.github/workflows/ci-cd.yml), [simulate-canary-traffic.ps1](../scripts/simulate-canary-traffic.ps1) |
| 5 | **Security & DevSecOps (8)** | 3 least-privilege IAM users, scoped service roles (no root keys, zero hard-coded AWS keys in Git), GitHub OIDC, SSM KMS `SecureString` with `kms:ViaService` condition, S3 TLS-only policy, automated SAST + CVE gates. | [bootstrap-ssm.ps1](../scripts/bootstrap-ssm.ps1), [ci-cd.yml](../.github/workflows/ci-cd.yml) |
| 6 | **Monitoring & Reliability (7)** | Structured JSON logs (`7d` retention), 4-widget CloudWatch Dashboard, `LambdaErrorsAlarm` (`>= 1` in 60s) + `Api5xxAlarm`, confirmed SNS email notifications, live `v2` bug rollback verified. | [template.yaml](../infra/app/template.yaml#L253-L458) |
| 7 | **Cost & Hygiene (3)** | Serverless Always-Free / Free-Tier sizing (`$0.00/mo`), consistent tags (`Project`, `Environment`, `Owner`, `TeamNo`) on every resource, cost breakdown doc, and `cleanup.ps1` script. | [cost-estimate.md](cost-estimate.md), [cleanup.ps1](../scripts/cleanup.ps1) |
| 8 | **Docs & Git (5)** | Detailed `README.md` + `PROJECT-GUIDE.md`, 3 feature branches (`feat/api-sam`, `feat/cicd-canary`, `feat/security-monitoring`), clean authored commits across all 3 GitHub accounts (`akshit-max`, `ankitjaiswal0`, `ADITYA2428IT`). | [README.md](../README.md), GitHub Branches & Contributors |
| 9 | **Demo & Viva (7)** | Interactive UI (`frontend/index.html`), Postman suite (`tests/postman/`), clear role division, and ready SAA-C03 trade-off answers below. | [frontend/index.html](../frontend/index.html), [tests/postman/](../tests/postman/feedback-api.postman_collection.json) |

> **Important Note if Faculty Ask "Why GitHub Actions for CI Instead of AWS CodeBuild?":**  
> Notice in `ESE_UseCases.xlsx`, **CodeBuild is NOT listed in UC06's Mandatory AWS Services** (`API Gateway, Lambda, DynamoDB, CloudFormation (SAM), CodePipeline, CodeDeploy, CloudWatch`). Additionally, fresh AWS accounts limit CodeBuild concurrency (`AccountLimitExceededException: 0 concurrent builds`), so using **GitHub Actions + IAM OIDC** delivers stronger DevSecOps (`cfn-lint`, `bandit`, `pip-audit`, `pytest`, keyless STS auth) while **AWS CodePipeline + CodeDeploy** run the native AWS Canary deployment.

---

## 4. Well-Architected Framework Mapping (Memorize 1 Line Per Pillar)

| Pillar | What We Built |
|---|---|
| **Operational Excellence** | 100% IaC (`template.yaml` + `pipeline.yaml`), `cfn-lint` checks, structured JSON Lambda logs, and a 4-widget CloudWatch Dashboard. |
| **Security** | 3 separate IAM users, keyless GitHub OIDC, KMS-encrypted SSM `SecureString` (`kms:ViaService`), S3 TLS-only policy, DynamoDB SSE, `bandit` + `pip-audit` gates. |
| **Reliability** | Multi-AZ serverless services, immutable Lambda versions + `live` alias, `Canary10Percent5Minutes` 10% blast-radius cap, CloudWatch auto-rollback, SNS alerts. |
| **Performance Efficiency** | Lightweight Python 3.12 runtime, DynamoDB `CourseIndex` GSI (fast `Query` by `course_code` instead of full `Scan`), module-level SSM config caching. |
| **Cost Optimization** | `PAY_PER_REQUEST` DynamoDB, Free-Tier Lambda/API Gateway/SNS/CloudWatch, `7-day` log retention, `30-day` S3 old-version expiry, AWS-managed KMS (`$0` key fee). |
| **Sustainability** | Scale-to-zero serverless compute — consumes zero idle EC2/RDS CPU or power between student requests. |

---

## 5. Every Member's Exact Demo Role & Viva Q&A Bank

### Member 1: Akshit Bhandula (`202401100600018` · `feat/api-sam`)
**You Own & Demo:** The live Feedback App (`frontend/index.html`), API Gateway + Lambda CRUD (`src/feedback_api/app.py`), DynamoDB (`FeedbackTable` + `CourseIndex`), SAM `template.yaml`, unit tests (`pytest`), and Postman collection.

**What You Say in Demo (~2 mins):**  
> *"I built the serverless CRUD API, database schema, AWS SAM IaC template, unit tests, and demo UI. Instead of running EC2 + SQL 24/7, API Gateway routes `/feedback` and `/health` through Lambda Python 3.12 to DynamoDB On-Demand. Using SAM's `AutoPublishAlias: live` and `Canary10Percent5Minutes`, CloudFormation manages Lambda versions and traffic shifting directly from code."*

**Top Viva Questions for Member 1:**
1. **Why AWS SAM instead of Terraform or clicking in the AWS Console?**  
   *Answer:* Manual console builds cause configuration drift and cannot be cleanly recreated or destroyed. SAM extends CloudFormation specifically for serverless apps — two lines (`AutoPublishAlias: live` and `DeploymentPreference`) generate versions, aliases, and CodeDeploy Canary hooks that take ~200 lines in raw CloudFormation or Terraform.
2. **Why DynamoDB (`PAY_PER_REQUEST`) instead of Amazon RDS?**  
   *Answer:* Serverless Lambda spins up/down on demand and shouldn't exhaust SQL connection pools. DynamoDB scales seamlessly via HTTPS API calls, supports flexible JSON feedback documents, has `CourseIndex` GSI for fast course filtering, and stays `$0` on Free Tier.
3. **Why does `app.py` use `DecimalEncoder` and module-level caching (`_cached_config`)?**  
   *Answer:* DynamoDB returns numbers as Python `Decimal` objects which standard `json.dumps` cannot serialize, so `DecimalEncoder` converts them cleanly. Caching SSM parameters across warm Lambda invocations avoids extra API calls and cuts latency.
4. **How did your `v2.0.0` demo bug pass unit tests (`pytest`) but fail in AWS production?**  
   *Answer:* `v2.0.0` added `"department"` on new writes and assumed every item returned by `GET /feedback` had `"department"`. Unit tests run against a clean in-memory DB with only `v2` records, so `pytest` passed `7/7`. In live AWS DynamoDB, older `v1.0.0` records lacked `"department"`, triggering a `KeyError` (`HTTP 502`) only on the 10% Canary slice.

---

### Member 2: Ankit Jaiswal (`202401100600028` · `feat/cicd-canary`)
**You Own & Demo:** CI/CD automation (`.github/workflows/ci-cd.yml`), OIDC setup, `infra/pipeline/pipeline.yaml`, CodePipeline + CodeDeploy Canary traffic shifting, and `scripts/simulate-canary-traffic.ps1`.

**What You Say in Demo (~2 mins):**  
> *"I built the automated CI/CD pipeline and Canary release strategy. Every push to `main` triggers GitHub Actions to run linting, SAST (`bandit`), CVE audit (`pip-audit`), unit tests (`pytest`), and `sam package`. It authenticates to AWS via OIDC with zero stored keys, uploads to S3, and AWS CodePipeline deploys through CodeDeploy `Canary10Percent5Minutes` — shifting 10% traffic first and rolling back automatically if alarms fire."*

**Top Viva Questions for Member 2:**
1. **What is the difference between Rolling, Blue-Green, and Canary deployments — and why pick Canary here?**  
   *Answer:* Rolling updates replace servers batch-by-batch without easy instant cutback. Blue-Green switches 100% traffic at once to a parallel stack. **Canary (`10%` for `5 mins`)** exposes only 10% of users to a new version first, limiting blast radius while giving CloudWatch real traffic metrics before full promotion.
2. **How do Lambda Versions and Aliases make Canary traffic shifting possible?**  
   *Answer:* Lambda **Versions** (`#2`, `#3`, `#7`) are immutable code snapshots. The **`live` Alias** is a stable pointer in front of them — CodeDeploy updates its `RoutingConfig` weight from `100% v1` → `90% v1 / 10% v2` → `100% v2` (or `100% v1` on rollback).
3. **Why did you use IAM OIDC instead of putting AWS access keys in GitHub Secrets?**  
   *Answer:* Static IAM keys can leak and never expire automatically. OIDC lets GitHub issue a signed short-lived JWT restricted strictly to repo `akshit-max/AWS-ESE-` and branch `main`, which AWS STS swaps for temporary credentials valid only for that workflow run.
4. **How do you make sure the `10%` Canary actually receives requests during a short exam demo?**  
   *Answer:* Clicking **`Run Canary Burst` with `40 reqs`** in the UI (or running `simulate-canary-traffic.ps1 -Count 40`) sends 40 back-to-back GET requests — statistically guaranteeing multiple requests land on the 10% Canary within seconds (`0.9^40 ≈ 1.4%` miss chance).

---

### Member 3: Aditya Gautam (`202401100600009` · `feat/security-monitoring`)
**You Own & Demo:** Security (3 least-privilege IAM users, IAM service roles, KMS/SSM `SecureString`), Monitoring (CloudWatch Dashboard, `LambdaErrorsAlarm`, `Api5xxAlarm`, SNS Gmail notifications), Cost Estimate (`docs/cost-estimate.md`), `scripts/cleanup.ps1`, and documentation.

**What You Say in Demo (~2 mins):**  
> *"I handled security, monitoring, cost hygiene, and documentation. In AWS account `373220260801`, each teammate uses a separate least-privilege IAM profile (`member1-api`, `member2-cicd`, `member3-secops`), and the delete admin token stays encrypted as an SSM `SecureString` via KMS. CloudWatch monitors Lambda errors and latency; if `Errors >= 1` in 60 seconds, CodeDeploy rolls back and SNS emails us immediately. Everything runs within the `$0` Free Tier and cleans up cleanly with `cleanup.ps1`."*

**Top Viva Questions for Member 3:**
1. **How did you enforce least-privilege security across team members and AWS services?**  
   *Answer:* Nobody uses root keys or hardcoded keys in Git. All 3 teammates have separate scoped IAM groups/users, `FeedbackLambdaRole` can only access its own DynamoDB table/index, own log group, and `/it317e-feedback-api/dev/*` SSM parameters (with `kms:ViaService` condition), and the S3 artifact bucket blocks unencrypted or non-HTTPS (`aws:SecureTransport: false`) traffic.
2. **How are secrets protected in this project (`DELETE /feedback/{id}`)?**  
   *Answer:* `bootstrap-ssm.ps1` stores the admin key as an AWS KMS-encrypted **SSM `SecureString`** at `/it317e-feedback-api/dev/admin-key`. Lambda decrypts it securely at runtime and compares `X-Admin-Key` using constant-time `hmac.compare_digest` (`403 Forbidden` if missing or wrong).
3. **Why did you set `TreatMissingData: notBreaching` on `LambdaErrorsAlarm`?**  
   *Answer:* If no students call the API during an idle minute, missing metric datapoints shouldn't look like a failure (`INSUFFICIENT_DATA` or `ALARM`); `notBreaching` treats quiet periods as healthy so CodeDeploy can safely complete healthy rollouts.
4. **How do you prove Cost Awareness & Clean Teardown (Criterion 7)?**  
   *Answer:* All stack resources carry `Project`, `Environment`, `Owner`, and `TeamNo` tags, run serverlessly on Free Tier (`$0.00/mo` documented in `docs/cost-estimate.md` + AWS Pricing Calculator), and [scripts/cleanup.ps1](../scripts/cleanup.ps1) deletes the SAM stack, empties all S3 object versions (including delete markers), deletes the pipeline stack, and removes SSM parameters after the demo.

---

## 6. Exam-Day Live Demo Checklist (~6 Minutes)

### Pre-Demo Prep (Before Walking Up to Faculty)
1. Ensure clean **`v1.0.0`** is live and at least **1 item** exists in DynamoDB (`count >= 1`).
2. Start the frontend server locally if not running:
   ```powershell
   python -m http.server 5500 -d frontend
   ```
3. Open **5 browser tabs** (signed into AWS account **`373220260801`** in **`ap-south-1` Mumbai**):
   - Tab 1: **GitHub Repo** (`akshit-max/AWS-ESE-` — showing `4` branches, `Insights → Contributors`, and green Actions run)
   - Tab 2: **Frontend UI** (`http://localhost:5500/`)
   - Tab 3: **AWS CodePipeline & CodeDeploy**
   - Tab 4: **CloudWatch Dashboard & Alarms**
   - Tab 5: **Gmail (`akshitbhandula@gmail.com`)**
4. **Pro Tip:** Push the 3-line `v2.0.0` bug commit ~3 minutes *before* your team's slot starts so CodeDeploy opens the `90% / 10%` Canary window right when you reach the live demo!

### Evidence Checklist for `docs/evidence/` (Screenshots to Save Before & After Exam)
1. `docs/evidence/pricing-calculator.png` — `$0.00` monthly estimate from `calculator.aws` (`ap-south-1`)
2. `docs/evidence/codedeploy-canary-rollback.png` — CodeDeploy showing `Stopped` / `ALARM_ACTIVE` (like our rehearsal `d-AT79MPF6M`)
3. `docs/evidence/cloudwatch-alarm-dashboard.png` — CloudWatch Dashboard spike + `it317e-feedback-api-dev-lambda-errors` alarm history
4. `docs/evidence/sns-alert-email.png` — Gmail `AWS Notification - ALARM` email
5. `docs/evidence/cleanup-proof.png` — Screenshot of [cleanup.ps1](../scripts/cleanup.ps1) output + empty CloudFormation/Lambda/S3 console **after** your final evaluation

*(Always keep a **3-minute screen recording** of the full working demo + rollback as an exam-day Wi-Fi backup!)*
