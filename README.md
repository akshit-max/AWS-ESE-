# IT317E DevOps Engineering (ESE) — UC06: Serverless Student Feedback REST API with Canary Releases

> **Course:** DevOps Engineering (IT317E) | **Use Case:** UC06 (Unit 2 & 3 | CO2, CO3)  
> **Team Number:** `TBD` | **Region:** `ap-south-1` (AWS Free Tier)

A production-style, 100% Infrastructure-as-Code **Serverless Student Feedback REST API** built with **API Gateway, AWS Lambda (Python 3.12), DynamoDB, AWS SAM, GitHub Actions (OIDC), AWS CodePipeline, CodeDeploy Canary Releases, CloudWatch, SNS, and SSM Parameter Store**.

> **Team Study Guide & Full Report:** Read [docs/PROJECT-GUIDE.md](docs/PROJECT-GUIDE.md) for a plain-English walkthrough, 70-mark rubric audit, and per-member Viva Q&A scripts.

---

## 1. Problem Statement & Requirements
A college student feedback service needs frequent feature updates with minimal blast radius. Instead of provisioning idle EC2 servers or exposing all users to broken releases, the system:
1. Exposes a CRUD REST API (`GET /health`, `POST /feedback`, `GET /feedback`, `GET /feedback/{id}`, `PUT /feedback/{id}`, `DELETE /feedback/{id}`).
2. Defines 100% of infrastructure in modular, parameterised CloudFormation / AWS SAM templates (`dev` and `prod` parity).
3. Uses **Lambda immutable versions and the `live` alias** with **AWS CodeDeploy `Canary10Percent5Minutes`** traffic shifting.
4. Enforces **DevSecOps gates** (`cfn-lint`, `bandit`, `pip-audit`, `pytest`) in GitHub Actions (authenticating via **IAM OIDC Federation**—zero stored AWS keys) before packaging artifacts to S3.
5. Automatically triggers **AWS CodePipeline → CloudFormation → CodeDeploy Canary**, rolling back to the previous stable version and emailing the team via **SNS** if a **CloudWatch Error Alarm** fires during the canary window.

---

## 2. Architecture & Data Flow

![UC06 Architecture Diagram](docs/architecture-diagram.png)

```mermaid
flowchart LR
    Dev["Developer Push<br/>(feat/* -> PR -> main)"] --> GHA["GitHub Actions CI<br/>cfn-lint | bandit | pip-audit | pytest | sam package"]
    GHA -->|"OIDC Short-Lived Token<br/>(Zero Stored AWS Keys)"| S3["Versioned S3 Artifact Bucket<br/>(SSE-AES256 + TLS-Only Policy)"]
    S3 -->|S3 Source Trigger| CP["AWS CodePipeline<br/>(V1 Pipeline)"]
    CP --> CFN["CloudFormation Deploy<br/>(SAM Transform + CodeDeploy Hook)"]

    subgraph MultiAZ["AWS-Managed Multi-AZ Serverless Boundary (TLS 1.2+ & Least-Privilege IAM)"]
        Client["Student / Postman Client"] -->|HTTPS| APIGW["Amazon API Gateway<br/>(REST API + Metrics)"]
        APIGW -->|Alias: live| CD["AWS CodeDeploy<br/>Canary10Percent5Minutes"]
        CD -->|90% Traffic| L1["Lambda v1 (Stable)"]
        CD -->|10% Traffic| L2["Lambda v2 (Canary)"]
        L1 --> DDB["Amazon DynamoDB<br/>(On-Demand + CourseIndex GSI + SSE)"]
        L2 --> DDB
        L1 --> SSM["SSM Parameter Store<br/>(Config + KMS SecureString)"]
        L2 --> SSM
    end

    L2 -->|Errors >= 1 in 60s| CW["CloudWatch Alarm<br/>& 4-Widget Dashboard"]
    CW -->|Auto-Rollback Trigger| CD
    CW -->|Alert & Recovery Email| SNS["Amazon SNS Topic"]
```

### Networking & Multi-AZ Design Justification
- **Why AWS-Managed Multi-AZ (No Custom VPC / NAT Gateway):** API Gateway, AWS Lambda, and DynamoDB natively run across multiple Availability Zones inside AWS-managed VPCs with automatic fault tolerance. Attaching Lambda to a custom VPC when no private RDS/EC2 resource exists adds cold-start latency and requires a NAT Gateway (~$32+/month), breaking Free Tier cost hygiene without adding security value. Network isolation and encryption are instead enforced via **HTTPS/TLS endpoints**, **API Gateway CORS/stage boundaries**, **S3 TLS-only bucket policies**, and **scoped IAM execution roles**.

### Mapping to the AWS Well-Architected Framework (6 Pillars)
| Pillar | How Implemented in This Project |
|---|---|
| **Operational Excellence** | 100% IaC (`infra/app/template.yaml`, `infra/pipeline/pipeline.yaml`), automated CI/CD, `cfn-lint` validation, structured JSON Lambda logs, and a 4-widget CloudWatch Dashboard. |
| **Security** | Least-privilege IAM per role (no root keys, no wildcards where avoidable), SSM `SecureString` encrypted via AWS KMS (`kms:ViaService` condition), DynamoDB & S3 encryption at rest, S3 TLS-only policy, and `bandit` + `pip-audit` SAST/CVE build gates. |
| **Reliability** | Multi-AZ managed serverless compute & database, immutable Lambda versions + `live` alias, `Canary10Percent5Minutes` blast-radius limit, CloudWatch Error Alarm (`Errors >= 1`) wired to CodeDeploy automatic rollback, and SNS notifications. |
| **Performance Efficiency** | Python 3.12 lightweight runtime (built-in `boto3`), DynamoDB `CourseIndex` GSI for `O(1)`/`Query` course lookups without full scans, and module-level SSM config caching. |
| **Cost Optimization** | Pay-per-request DynamoDB, Always-Free Lambda/CloudWatch/SNS/CodeBuild tiers, 7-day log retention, 30-day S3 noncurrent version expiry, and AWS-managed KMS (`$0` key fee). See [docs/cost-estimate.md](docs/cost-estimate.md). |
| **Sustainability** | Serverless scale-to-zero architecture consumes zero idle EC2/RDS compute between requests. |

---

## 3. Repository Structure & Team Ownership

```text
├── .gitignore
├── .github/workflows/ci-cd.yml          # Member 2 + 3: OIDC CI, Lint, Bandit, pip-audit, pytest, SAM package
├── samconfig.toml                       # Member 1: dev/prod parameterised deploy profiles
├── frontend/
│   └── index.html                       # Member 1: Live Student Feedback & Canary Traffic Visualizer UI
├── src/feedback_api/
│   ├── app.py                           # Member 1: CRUD REST API + structured logs + SSM lookup
│   └── requirements.txt
├── tests/
│   ├── unit/test_feedback_api.py        # Member 1: Pytest suite with in-memory DynamoDB stub
│   └── postman/                         # Member 1: Postman collection & environment
├── infra/
│   ├── app/template.yaml                # Member 1, 2, 3: API GW, Lambda, Canary, DynamoDB, CW, SNS, IAM
│   └── pipeline/pipeline.yaml           # Member 2 + 3: CodePipeline (S3 Source), OIDC Role, Scoped IAM
├── scripts/
│   ├── bootstrap-ssm.ps1                # Member 3: Creates KMS-encrypted SSM SecureString admin key
│   ├── simulate-canary-traffic.ps1      # Member 2: Traffic burst + version split / alarm trigger
│   └── cleanup.ps1                      # Member 3: Empties S3 versions + deletes all stacks
└── docs/
    ├── architecture-diagram.png         # Member 3: High-resolution Multi-AZ & CI/CD diagram
    ├── architecture-diagram.svg         # Member 3: Editable vector source diagram
    ├── PROJECT-GUIDE.md                 # Member 3: Plain-English report & 3-member Viva guide
    ├── cost-estimate.md                 # Member 3: Free Tier & Pricing Calculator breakdown
    └── evidence/                        # Screenshots of Canary, Rollback, SNS, Cleanup
```

### Individual Member Roles (For Viva & Git Attribution)
| Role | Branch | Member Name & Roll No | Core Responsibilities |
|---|---|---|---|
| **Member 1** | `feat/api-sam` | `Akshit Bhandula (202401100600018 · @akshit-max)` | Lambda CRUD API (`app.py`), DynamoDB GSI, `infra/app/template.yaml`, `samconfig.toml`, `frontend/index.html`, unit tests, Postman collection |
| **Member 2** | `feat/cicd-canary` | `Ankit Jaiswal (202401100600028 · @ankitjaiswal0)` | `pipeline.yaml`, `.github/workflows/ci-cd.yml` (OIDC + CI gates), CodeDeploy Canary (`Canary10Percent5Minutes`), `simulate-canary-traffic.ps1` |
| **Member 3** | `feat/security-monitoring` | `Aditya Gautam (202401100600009 · @ADITYA2428IT)` | Least-privilege IAM + OIDC role, SSM `SecureString`/KMS, `bandit`/`pip-audit`/`cfn-lint`, CloudWatch Dashboard & Alarms, SNS, `README.md`, cost & `cleanup.ps1` |

---

## 4. Setup & Deployment Steps

### Prerequisites
- 1 AWS Free Tier account (`ap-south-1`) with **3 separate least-privilege IAM users** (one per teammate) and local `aws configure`.
- Python 3.12, Git, AWS CLI v2, and AWS SAM CLI installed locally.

### Step 1: Run Local Verification (Optional Before Push)
```powershell
pip install -r src/feedback_api/requirements.txt pytest bandit pip-audit cfn-lint
cfn-lint infra/app/template.yaml infra/pipeline/pipeline.yaml
bandit -r src/ -ll
pip-audit -r src/feedback_api/requirements.txt
pytest tests/unit -v
```

### Step 2: Bootstrap Encrypted Admin Secret in SSM Parameter Store
```powershell
.\scripts\bootstrap-ssm.ps1 -Environment dev -Region ap-south-1 -Profile member3-secops
```
*(Enter any strong demo admin key when prompted; use the same value locally in Postman's `admin_key` environment variable for `DELETE /feedback/{id}`.)*

### Step 3: Deploy CI/CD Pipeline Stack
```powershell
aws cloudformation deploy `
  --template-file infra/pipeline/pipeline.yaml `
  --stack-name it317e-feedback-api-dev-pipeline `
  --capabilities CAPABILITY_NAMED_IAM `
  --region ap-south-1 `
  --profile member2-cicd `
  --parameter-overrides `
    GitHubOwner=akshit-max `
    GitHubRepo=AWS-ESE- `
    Environment=dev `
    AlertEmail=akshitbhandula@gmail.com
```
1. **One-Time Console Step 1 (GitHub OIDC Provider):** Open *AWS Console -> IAM -> Identity providers -> Add provider* -> choose **OpenID Connect** -> Provider URL: `https://token.actions.githubusercontent.com` -> Audience: `sts.amazonaws.com` -> **Add provider** (zero stored AWS keys in GitHub!).
2. **One-Time Console Step 2 (SNS Email):** Confirm the subscription email sent by AWS SNS to `akshitbhandula@gmail.com`.
3. Push to `main` (or trigger the GitHub Actions workflow) so packaged SAM artifacts upload to S3 and **AWS CodePipeline** (`it317e-feedback-api-dev-pipeline`) deploys `v1` via CodeDeploy Canary.

### Step 4: Open Live Frontend Demo UI (Optional Visual Console)
Open `frontend/index.html` directly in your browser (or serve it with `python -m http.server 5500 -d frontend`) to submit/inspect/edit/delete feedback and run live Canary traffic bursts.

---

## 5. Live Exam Demo & Canary Auto-Rollback Playbook

### Pre-Demo Preparation
- Ensure healthy **`v1.0.0`** is already deployed and `POST /feedback` has at least **1 item stored in DynamoDB**.
- Open browser tabs: **GitHub (Contributors/Actions)**, **CodePipeline**, **CodeDeploy**, **CloudWatch (Dashboard & Alarms)**, **Email Inbox**, and **Postman**.

### Live Demo Flow (~5 Minutes)
1. **Verify Healthy `v1`:** Run `GET /health` and `GET /feedback` in Postman (shows `"app_version": "1.0.0"`).
2. **Push Realistic `v2` Regression:** In `src/feedback_api/app.py`, bump `APP_VERSION = "2.0.0"` and introduce a runtime defect on legacy `v1` records in `_handle_list_feedback` (e.g., accessing a new mandatory field `item["department"].upper()` on existing DynamoDB records created by `v1`, while unit tests pass on `v2`-shaped test items). Commit and push to `main`.
3. **Watch Automated CI/CD:** Show GitHub Actions run (`cfn-lint`, `bandit`, `pip-audit`, `pytest`, `sam package` -> S3) and **AWS CodePipeline** trigger `Source -> DeployCanary`.
4. **Observe Canary Split & Trigger Auto-Rollback:** Once CodeDeploy shifts **10% traffic to `v2`**, click **`Run Canary Burst (40 reqs)`** on `GET /feedback` in [frontend/index.html](frontend/index.html) or run:
   ```powershell
   .\scripts\simulate-canary-traffic.ps1 -ApiBaseUrl "<ApiBaseUrl>" -Endpoint feedback -Count 40
   ```
   - Watch ~90% of requests succeed on `v1` while ~10% hit `v2` and fail with HTTP `502`/`500`.
   - Within ~60 seconds, `it317e-feedback-api-dev-lambda-errors` flips to **`ALARM`**.
   - **CodeDeploy** immediately stops traffic shifting, routes **100% traffic back to `v1`**, CloudFormation rolls back (`UPDATE_ROLLBACK_COMPLETE`), and **Amazon SNS** emails the alert!
5. **Confirm Zero-Downtime Recovery:** Hit `GET /feedback` in Postman to prove `v1` stayed healthy.

---

## 6. Cleanup After Exam (Mandatory for Criterion 7)
```powershell
.\scripts\cleanup.ps1 -Environment dev -Region ap-south-1 -Profile member2-cicd -SecOpsProfile member3-secops -ApiProfile member1-api
```
Save a screenshot of the verification output and empty AWS Console in `docs/evidence/cleanup-proof.png`.
