-- A Mission Control store as schema version 5 left it (the SCHEMA of store.py at 592b530, before RFC-0040 step S3), with a
-- site that has everything a site has: areas, objects, guardrails, a dock, a robot at it, a goal and a run that used it.
-- tests/test_site_maps_migration.py loads this into a SQLite file and opens it with the current Store.
CREATE TABLE sites (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, frame TEXT NOT NULL DEFAULT 'site',
  dock_pose TEXT, guardrails TEXT NOT NULL DEFAULT '[]', retired INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE areas (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, name TEXT NOT NULL, type TEXT,
  outline TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY (site_id, id));
CREATE TABLE objects (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, kind TEXT NOT NULL, label TEXT,
  x REAL NOT NULL, y REAL NOT NULL, parts TEXT NOT NULL, confirmed INTEGER NOT NULL,
  landmark REAL NOT NULL, permanence REAL, confidence REAL NOT NULL, n INTEGER NOT NULL,
  unique_kind INTEGER NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL,
  seen_by TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY (site_id, id));
CREATE TABLE robot_sites (robot_id TEXT PRIMARY KEY, site_id TEXT NOT NULL REFERENCES sites(id));
CREATE TABLE goals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, folder TEXT NOT NULL, spec TEXT NOT NULL,
  retired INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE goal_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id INTEGER REFERENCES goals(id), goal TEXT NOT NULL,
  robot TEXT NOT NULL, site_id TEXT, target TEXT NOT NULL, state TEXT NOT NULL, reason TEXT,
  progress TEXT, result TEXT, broken TEXT, guardrails TEXT NOT NULL, conditions TEXT NOT NULL,
  run_key TEXT, as_expected INTEGER, created_at REAL NOT NULL, started_at REAL, ended_at REAL,
  parent_id INTEGER, share TEXT, client TEXT, facts TEXT);
CREATE TABLE tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT, client TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,
  created_at REAL NOT NULL, revoked_at REAL);
CREATE TABLE decisions (
  run_id INTEGER NOT NULL REFERENCES goal_runs(id), n INTEGER NOT NULL, at REAL NOT NULL,
  text TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (run_id, n));
CREATE TABLE anomalies (
  run_id INTEGER NOT NULL REFERENCES goal_runs(id), n INTEGER NOT NULL, at REAL NOT NULL,
  data TEXT NOT NULL, PRIMARY KEY (run_id, n));

INSERT INTO sites (id, name, kind, frame, dock_pose, guardrails, retired, created_at, updated_at) VALUES
  ('home', 'Home', 'apartment', 'site', '{"x":0.5,"y":0.25,"yaw":1.5,"robot":"fake-1"}', '[{"name":"no_go_area","area":"hall"}]', 0, 100.0, 110.0),
  ('garden', 'Garden', 'garden', 'site', NULL, '[]', 0, 120.0, 120.0),
  ('old-course', 'Old course', 'the challenge course', 'site', NULL, '[]', 1, 90.0, 95.0);
INSERT INTO areas (site_id, id, name, type, outline, created_at, updated_at) VALUES
  ('home', 'kitchen', 'Kitchen', 'kitchen', '[[0,0],[4,0],[4,4],[0,4]]', 101.0, 101.0),
  ('home', 'hall', 'Hall', NULL, '[[4,0],[6,0],[6,4],[4,4]]', 102.0, 102.0);
INSERT INTO objects (site_id, id, kind, label, x, y, parts, confirmed, landmark, permanence, confidence, n, unique_kind, first_seen, last_seen, seen_by, evidence) VALUES
  ('home', 'obj-1', 'fridge', 'the cold box', 3.5, 1.0, '[[3.5,1.0,0.3,0.3,0.0,0.0,1.7]]', 1, 0.8, NULL, 0.9, 4, 1, 103.0, 109.0, '["fake-1"]', '[]');
INSERT INTO robot_sites (robot_id, site_id) VALUES ('fake-1', 'home');
INSERT INTO goals (id, name, folder, spec, retired, created_at, updated_at) VALUES
  (1, 'fridge', 'kitchen', '{"kind":"go_to_object","params":{"kind":"fridge"}}', 0, 104.0, 104.0);
INSERT INTO goal_runs (id, goal_id, goal, robot, site_id, target, state, reason, progress, result, broken, guardrails, conditions, run_key, as_expected, created_at, started_at, ended_at, parent_id, share, client, facts) VALUES
  (1, 1, '{"kind":"go_to_object"}', 'fake-1', 'home', 'sim', 'reached', NULL, NULL, '{}', NULL, '[]', '{"start_pose":{"x":0.5,"y":0.25,"yaw":0.0}}', 'k1', 1, 105.0, 105.5, 108.0, NULL, NULL, 'api', NULL);
INSERT INTO decisions (run_id, n, at, text, data) VALUES (1, 1, 106.0, 'heading for the fridge', '{}');
INSERT INTO tokens (id, client, hash, created_at, revoked_at) VALUES (1, 'operator-laptop', 'abc123', 99.0, NULL);
PRAGMA user_version = 5;
