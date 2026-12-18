# Incident report INV-R018657-qwen3_4b-instruct-2507-q4_K_M-20261213T150015Z

- Record: R018657  |  model: qwen3:4b-instruct-2507-q4_K_M  |  prompt: v4
- Investigation status: complete  |  validator: passed
- Detector (lgbm-1bd127382e1f): dos (scores {'benign': 1.57121e-06, 'bruteforce': 3.24992e-07, 'dos': 0.999997, 'probe': 1.0248e-06})

## Assessment
- Decision: **attack**  |  suspected class: dos  |  severity: high  |  certainty (agent): high

## Key findings
- The flow has a very long duration of 292.389 seconds, which is far above the benign median of 0.251827 seconds, indicating abnormal persistence.  [C2.duration]
- The flow sends 128 source packets, which is far above the benign median of 6 packets, suggesting excessive communication activity.  [C2.src_pkts, C3.src_pkts]
- The flow uses UDP on port 22, which is highly unusual as port 22 is typically used for SSH over TCP, and UDP usage on this port is rare and not typical of benign traffic.  [C2.dst_port, C3.dst_port, ZEEK-history#p1, ZEEK-history#p2]
- The connection state is S0, meaning the connection attempt was seen but no reply was received, which is consistent with a denial-of-service attempt by flooding the system with unsolicited requests.  [C2.conn_state, ZEEK-conn_state#S0]

**Alternatives:** none

**Limitations:** The destination byte count is zero, which may indicate a one-way connection, but this is not sufficient to rule out benign behavior; however, the combination of long duration, high packet count, and UDP on port 22 strongly suggests an attack.

**Recommended response:** Block or rate-limit the source IP address associated with this flow to prevent further resource consumption or denial-of-service attempts.

## Validator
- no problems found

Trace: `INV-R018657-qwen3_4b-instruct-2507-q4_K_M-20261213T150015Z.jsonl`
