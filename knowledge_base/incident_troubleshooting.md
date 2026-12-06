# Incident Troubleshooting

## Monitoring agent offline

Confirm the host is running and can reach the CloudPulse ingest endpoint over HTTPS. Check that the agent service is active, its API key is current, and system time is synchronized. Review the agent log for authentication or connection errors. If it remains offline, provide Support with the agent version, host identifier, and approximate start time; never include the API key.

## High CPU alerts

The default high CPU alert triggers when CPU utilization is above 85% for five consecutive minutes. Confirm the monitor is enabled and its evaluation window and notification destination are correct. Review the metric history before changing the threshold; workloads with sustained usage may need a workload-specific threshold.

## Dashboard latency

Check CloudPulse service status and compare the affected dashboard with a smaller time range. Large time windows and high-cardinality queries can take longer to load. If latency persists, report the dashboard name, time range, and approximate occurrence to Support.

## Data gaps and service downtime

For missing production telemetry, active incidents, or suspected data loss, escalate to a human support specialist. Capture the affected project, metric or monitor, and approximate time range. Do not claim that data can be recovered until an engineer has investigated.
