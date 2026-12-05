# Cost log

Athena bills per byte scanned, with a minimum of 10 MB per query. Check the
current price per TB for eu-north-1 on the AWS Athena pricing page and use it
for the cost column: cost = data scanned in TB x price per TB.

Run time and data scanned are shown under the query result in the Athena
console (and in the workgroup's query history).

| Date | Query | Run time | Data scanned | Cost (USD) | Notes |
|------|-------|----------|--------------|------------|-------|
|      |       |          |              |            |       |

## Other costs

| Date | Service | What | Cost (USD) | Notes |
|------|---------|------|------------|-------|
|      | S3      | storage + requests |  | from Billing > Cost Explorer |
