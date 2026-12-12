# Cost Estimate & AWS Free Tier Verification (Criterion 7)

All resources in this UC06 solution are serverless, pay-per-use, tagged (`Project`, `Environment`, `Owner`, `TeamNo`), and scoped to stay within the **AWS Free Tier** in `ap-south-1` (Asia Pacific Mumbai).

## Monthly Cost Breakdown (Demo / Exam Workload)

| AWS Service | Configuration | Free Tier Allowance | Estimated Exam Usage | Est. Monthly Cost |
|---|---|---|---|---|
| **AWS Lambda** | Python 3.12, 256 MB RAM, 10s timeout | 1M requests + 400,000 GB-seconds / month (Always Free) | ~2,000 requests (~500 GB-s) | **$0.00** |
| **Amazon API Gateway** | REST API (`Edge/Regional`), CloudWatch metrics | 1M API calls / month (12-month Free Tier) | ~2,000 calls | **$0.00** |
| **Amazon DynamoDB** | `PAY_PER_REQUEST`, 1 GSI (`CourseIndex`), AWS-owned encryption | 25 GB storage + 25 WCU/RCU equivalent Free Tier | < 5 MB, ~5,000 reads/writes | **$0.00** |
| **AWS CodePipeline** | 1 V1 pipeline (S3 Source -> CloudFormation Deploy) | 1 free active pipeline / month | 1 pipeline | **$0.00** |
| **GitHub Actions CI** | Ubuntu runner (`ubuntu-latest`) with OIDC auth | 2,000 free minutes / month | ~20 runs (~25 mins total) | **$0.00** |
| **AWS CodeDeploy** | Lambda Canary traffic shifting | Free for AWS Lambda deployments | ~15 deployments | **$0.00** |
| **Amazon S3** | Versioned artifact bucket + 30-day lifecycle expiry | 5 GB Standard storage, 20k GET, 2k PUT (12-month Free Tier) | < 50 MB | **$0.00** |
| **Amazon CloudWatch** | 1 Dashboard, 2 Alarms, 7-day Log retention | 3 Dashboards, 10 Alarms, 5 GB Log ingestion (Always Free) | 1 Dashboard, 2 Alarms, < 50 MB logs | **$0.00** |
| **Amazon SNS** | Email alerts on alarm/recovery | 1,000 email notifications / month (Always Free) | < 30 emails | **$0.00** |
| **SSM Parameter Store + AWS KMS** | 1 Standard String + 1 Standard SecureString (`alias/aws/ssm`) | Unlimited Standard parameters + AWS-managed KMS key for SSM ($0 key fee) | ~200 reads | **$0.00** |

**Total Estimated Cost:** **$0.00 / month** (vs. >$35/month if EC2 + NAT Gateway + RDS + Customer-Managed KMS Key were provisioned).

## How to Capture AWS Pricing Calculator Proof
1. Open [AWS Pricing Calculator](https://calculator.aws/).
2. Select region **Asia Pacific (Mumbai) `ap-south-1`** and add:
   - **AWS Lambda:** 2,000 requests/month, 150 ms avg duration, 256 MB memory
   - **Amazon API Gateway:** REST API, 2,000 requests/month
   - **Amazon DynamoDB:** On-Demand, < 1 GB storage, 5,000 reads/writes
3. Export or screenshot the **$0.00** estimate and save it as `docs/evidence/pricing-calculator.png`.

## Post-Evaluation Cleanup Proof
Immediately after the final evaluation, run:
```powershell
.\scripts\cleanup.ps1 -Environment dev -Region ap-south-1 -Profile member2-cicd -SecOpsProfile member3-secops -ApiProfile member1-api
```
Save a screenshot of the script output and the empty AWS CloudFormation / Lambda / DynamoDB console in `docs/evidence/cleanup-proof.png`.

