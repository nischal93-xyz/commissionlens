export type Status = "ok" | "warn" | "fail";
export type CheckStatus = "pass" | "warn" | "fail";

export interface Fault {
  id: string;
  type: string;
  device: string;
  params: Record<string, unknown>;
  created_at: string;
  expected_discrepancy: string;
}

export interface Observation {
  endpoint: string;
  reachable: boolean;
  last_seen: string | null;
  latency_ms: number | null;
  identity: { type: string | null; unit_id: number; ip: string; firmware: string; heartbeat: number } | null;
  values: Record<string, number>;
}

export interface DeviceState {
  name: string;
  type: string | null;
  subnet: string | null;
  location: string | null;
  expected: { ip: string; unit_id: number; endpoint: string } | null;
  observed: Observation | null;
  status: Status;
  discrepancy_count: number;
  active_faults: Fault[];
}

export interface Discrepancy {
  device: string;
  type: string;
  severity: "critical" | "warning";
  expected: unknown;
  observed: unknown;
  timestamp: string;
  message: string;
  point: string | null;
}

export interface Check {
  device: string;
  check: string;
  status: CheckStatus;
  detail: string;
}

export interface Snapshot {
  revision: number;
  site: string;
  generated_at: string;
  summary: {
    devices: Record<Status, number>;
    discrepancies: number;
    critical: number;
    checks: Record<CheckStatus, number>;
    simulator_control_reachable: boolean;
  };
  devices: DeviceState[];
  discrepancies: Discrepancy[];
  checklist: Check[];
  faults: Fault[];
}

export interface Topology {
  site: string;
  subnets: { name: string; cidr: string; vlan: number | null }[];
  devices: { name: string; subnet: string }[];
}

export interface Scenario {
  name: string;
  label: string;
  description: string;
}
