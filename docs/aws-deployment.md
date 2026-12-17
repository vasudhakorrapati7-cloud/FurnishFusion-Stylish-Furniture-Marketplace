# FurnishFusion AWS Deployment & Public Website URL Guide

> **Important:** `http://127.0.0.1:5000` (`localhost`) only works on your own computer. To share FurnishFusion with other people over the internet, you must deploy it to a public cloud server (such as AWS EC2) and connect a domain name or load balancer URL.
> **Cost Warning:** Do not create paid AWS resources or purchase a domain unless you explicitly intend to incur AWS charges.

---

## 1. Architecture Overview

- **Application Load Balancer (ALB):** Gives you a public DNS URL (`*.elb.amazonaws.com`), terminates HTTPS (via AWS ACM certificate), forwards traffic to EC2 port `80` (Nginx), and checks `/health`.
- **Auto Scaling Group (ASG) + EC2:** Runs Nginx + Gunicorn (`wsgi:application`) across two Availability Zones.
- **IAM Roles:** Attach `deploy/iam/ec2-instance-policy.json` to `AppInstanceRole` (never store AWS keys in code or `.env`).
- **S3 Buckets:**
  - Public catalog assets (`S3_BUCKET_NAME`, optionally fronted by CloudFront `S3_CDN_DOMAIN`).
  - Private user uploads & room previews (`S3_PRIVATE_BUCKET_NAME`, `AES256` encryption, accessed via short-lived presigned URLs).
- **DynamoDB Tables:** Provisioned via `deploy/cloudformation/furnishfusion-aws.yaml` or `app/aws/dynamodb_service.py` (`DynamoDBRepositoryProvider`).
- **AWS Lambda:** `deploy/lambda/room_processor.py` with `deploy/iam/lambda-execution-policy.json`.
- **Amazon SES & CloudWatch:** Order confirmation emails and structured JSON logs (`/furnishfusion/app`).

---

## 2. Hosting Options (Getting a Public Website Link)

### Option A: Low-Cost Student Demo (Single EC2 + Nginx + Free Let's Encrypt HTTPS)
1. Launch one Amazon Linux / Ubuntu EC2 instance (`t2.micro` or `t3.micro`, AWS Free Tier eligible for 12 months on new accounts).
2. Open ports `80` (HTTP) and `443` (HTTPS) in the EC2 Security Group.
3. Clone/copy FurnishFusion to `/opt/furnishfusion` and install dependencies:
   ```bash
   python3 -m venv /opt/furnishfusion/.venv
   /opt/furnishfusion/.venv/bin/pip install -r /opt/furnishfusion/deploy/requirements-prod.txt
   ```
4. Create `/etc/furnishfusion/furnishfusion.env` (`chmod 600`) based on `.env.example` with a strong `SECRET_KEY`, `FLASK_ENV=production`, and `SESSION_COOKIE_SECURE=true`.
5. Install the systemd service & Nginx config:
   ```bash
   sudo cp deploy/ec2/furnishfusion.service /etc/systemd/system/
   sudo cp deploy/ec2/nginx-furnishfusion.conf /etc/nginx/conf.d/furnishfusion.conf
   sudo systemctl enable --now furnishfusion
   sudo systemctl reload nginx
   ```
6. Point your domain's **DNS A record** to your EC2 Elastic IP, then install a free SSL/TLS certificate with Certbot (`certbot --nginx -d yourdomain.com`).

### Option B: Production High-Availability (ALB + Auto Scaling + ACM HTTPS + DynamoDB + S3)
1. Deploy `deploy/cloudformation/furnishfusion-aws.yaml` (creates VPC, Subnets, ALB, Target Group, ASG, S3 Buckets, DynamoDB Tables, CloudWatch LogGroup, and IAM Role).
2. In **AWS Certificate Manager (ACM)**, request a free public SSL certificate for `yourdomain.com` and pass its ARN as `CertificateArn`.
3. In **Amazon Route 53** (or your domain registrar), create an **Alias / CNAME record** pointing `yourdomain.com` to the `PublicLoadBalancerDNS` output from CloudFormation.

---

## 3. AWS Services & Estimated Charges

| Service | Free Tier / Low-Traffic Notes | Potential Paid Charges |
| :--- | :--- | :--- |
| **EC2 (`t3.micro` / `t2.micro`)** | 750 hrs/month Free Tier (first 12 months) | ~$8–$10/month per instance after Free Tier |
| **Application Load Balancer (ALB)** | Not covered after Free Tier / hourly charge applies | ~$16–$22/month + LCU usage |
| **Route 53 Domain + Hosted Zone** | No Free Tier for domain registration | ~$12–$15/year per domain + $0.50/month per hosted zone |
| **ACM SSL/TLS Certificates** | **Free** when used with ALB or CloudFront | $0 |
| **Amazon S3** | 5 GB Free Tier (first 12 months) | ~$0.023/GB/month + request fees |
| **Amazon DynamoDB** | 25 GB storage Free Tier (Always Free) | Pay-per-request read/write units beyond Free Tier |
| **AWS Lambda & CloudWatch** | 1M requests/month Free Tier; 5 GB logs Free Tier | Minimal pay-per-use beyond Free Tier |
| **Amazon SES** | Free Tier when sent from EC2 (up to limits) | ~$0.10 per 1,000 emails |
