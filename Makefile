# robotics-lab — Makefile
#
# Layered tiers, as in the operator's other projects (flotilla, eval-harness):
#   - lint / test-gate / test-robot ROBOT=duck / test-observatory / test-mission-control / test-observatory-pages /
#     test-integration / test-observatory-image / test-mission-control-image  → atomic (one project, one kind of check)
#   - ci-fast                             → what every push must pass (fast feedback)
#   - ci                                  → what every merge must pass (full gate)
#   CI (.github/workflows/ci.yml) runs these same targets.
#   - run-gate / build-gate-image / run-gate-image / build-brick-programs  → run, package and program the LEGO robots' gate
#   - test-hardware                       → checks against the real NXT (manual, never in CI)
#   - docs-*                              → MkDocs site (preview + strict build) and markdownlint
#
# Convention (global AGENTS.md #17): end unattended runs with an exit signal:
#   make <target>; echo "MAKE_EXIT=$?"

SHELL          := /usr/bin/env bash
.SHELLFLAGS    := -eu -o pipefail -c
.DEFAULT_GOAL  := help

# ---- Tunables ----------------------------------------------------------------

# Temporary files go to the disk, not /tmp: /tmp here is a tmpfs whose ~1M inodes every session on the
# machine shares, and it filled on 2026-11-19. Each test also removes its own folder at exit.
TEST_TMP       ?= $(HOME)/.cache/robotics-lab-tests
export TMPDIR  := $(TEST_TMP)
$(shell mkdir -p $(TEST_TMP))

PYTHON         ?= python3
VENV_DIR       ?= .venv
VENV_BIN       := $(VENV_DIR)/bin
PIP            := $(VENV_BIN)/pip
MKDOCS         := $(VENV_BIN)/mkdocs

DOCS_REQS      := requirements-docs.txt
DOCS_PORT      ?= 8765
DOCS_BIND      ?= 127.0.0.1

# The gate (ADR-0041): `outpost-gate --robot R --env E --bind HOST:PORT`, installed in the NXT project's venv (GATE_DIR) for the LEGO robots.
# ROBOT picks the robot a per-robot target runs for (make test-gate ROBOT=ev3-base), ENV the environment (a simulator's name, or real).
ROBOT          := $(or $(strip $(ROBOT)),nxt-shooterbot)
ENV            := $(or $(strip $(ENV)),mujoco)
GATE_DIR        := robots/nxt-shooterbot
GATE_APP_DIR    := apps/nxt-web
GATE_PY         := $(GATE_DIR)/.venv/bin/python
GATE_BRICK_DIR  := apps/ev3-gate
GATE_PAGE       ?= 127.0.0.1:8000
GATE_BIND       ?= 127.0.0.1:8001
GATE_LINK       ?= auto
GATE_IMAGE      ?= outpost/gate:dev
GATE_DATA       ?= outpost-gate-data

OBSERVATORY_DIR     := apps/observatory
OBSERVATORY_IMAGE   ?= observatory:ci
MISSION_CONTROL_IMAGE       ?= mission-control:ci
MISSION_CONTROL_DIR    := apps/mission-control
# every simulator target runs under this (docs/wip/DUCK-SIM-FOR-AGENTS.md): one simulator job at a time, a human's or an agent's
SIM_LOCK       := $(abspath libs/simhost)/.venv/bin/outpost-host lock
MISSION_CONTROL_PORT   ?= 8060
MISSION_CONTROL_STATE  ?= /work/robotics-lab/state/control

# ---- Meta --------------------------------------------------------------------

.PHONY: help
help: ## Show this help (default target)
	@awk 'BEGIN {FS = ":.*##"; printf "Targets:\n"} \
		/^[a-zA-Z0-9_.-]+:.*##/ {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}' \
		$(MAKEFILE_LIST)

# ---- Atomic ------------------------------------------------------------------

.PHONY: sync-gate
sync-gate: ## Create/refresh the NXT project's venv from its lock (uv)
	@cd $(GATE_DIR) && uv sync --frozen --extra mujoco && echo "sync-gate PASS"

.PHONY: sync-mujoco
sync-mujoco: ## Create/refresh the MuJoCo world library's venv from its lock (uv, with the mujoco extra)
	@cd libs/mujoco && uv sync --frozen --extra mujoco --quiet && echo "sync-mujoco PASS"

.PHONY: test-mujoco
test-mujoco: sync-mujoco ## The LEGO robots' MuJoCo world (libs/mujoco, outpost_mujoco): the scene as MJCF, the world's interface, the EV3 base and the odometry, in the library's own environment; a SKIP where the meshes are not built
	@for t in test_mj_scene test_mj_world test_mj_ev3_base test_mj_odometry; do log=$$(mktemp); \
	  if (cd libs/mujoco && uv run --frozen --extra mujoco python tests/$$t.py) >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS libs/mujoco/tests/$$t.py"; \
	  else echo "FAIL libs/mujoco/tests/$$t.py"; cat $$log; rm -f $$log; echo "test-mujoco FAIL"; exit 1; fi; rm -f $$log; done
	@echo "test-mujoco PASS"

.PHONY: sync-mission-control
sync-mission-control: ## Create/refresh Mission Control's venv from its lock (uv; the gate and the run format are path sources, no robot's package)
	@cd $(MISSION_CONTROL_DIR) && uv sync --frozen && echo "sync-mission-control PASS"

.PHONY: sync-robots sync-observatory sync-libs test-libs test-web
sync-robots: ## Create/refresh the duck project's venv from its lock (uv, with its dev tools: the tests need rerun-sdk)
	@cd robots/duck && uv sync --frozen && echo "sync-robots PASS"

# The libraries' own tests (phase 5 step 1, the architecture review of 2026-11-22): each library in its own environment, no robot's
# package installed, so a library is proven without the duck (test_import: the runner imports with none). Tests of the runner that
# need a robot (its simulator files, its profile) stay in the duck's.
LIBS_TESTS := simhost:tests/test_check.py gateserver:tests/test_args.py runfile:tests/test_profile_schema.py runfile:tests/test_lag.py runfile:tests/test_before_evaluator.py runfile:tests/test_installation.py runfile:tests/test_truthcopy.py runfile:tests/test_viewer_messages.py runfile:tests/test_old_runs_identical.py runfile:tests/test_part_merge.py simhost:tests/test_simhost.py simhost:tests/test_lock.py simhost:tests/test_lock_command.py simhost:tests/test_service.py simhost:tests/test_adopt.py simhost:tests/test_reap.py \
              runfile:tests/test_profilestore.py runfile:tests/test_observatory_paths.py gate:tests/test_gate.py gateserver:tests/test_lease.py gateserver:tests/test_token.py runner:tests/test_gate_proxy.py \
              runfile:tests/test_profile_terms.py runfile:tests/test_catalogstatus.py runfile:tests/test_convert_profiles_v4.py runfile:tests/test_calibration_records.py runfile:tests/test_profile_texts.py runner:tests/test_profile_source.py runner:tests/test_navapi_notruth.py runner:tests/test_navapi_place.py runner:tests/test_navapi_token.py runner:tests/test_placement_wait.py runfile:tests/test_registration.py runner:tests/test_remote_contract.py runner:tests/test_hostsession_token.py runner:tests/test_course_scene_map.py navcore:tests/test_generic_payload.py runfile:tests/test_stops_before.py runfile:tests/test_store_anomaly.py runfile:tests/test_store_evaluated.py runfile:tests/test_scenefile.py runfile:tests/test_gridfile.py runfile:tests/test_goalspec.py runfile:tests/test_scenemap.py runner:tests/test_import.py runner:tests/test_scenemode.py runner:tests/test_navapi_scene_map.py runner:tests/test_guard_scene_layout.py runner:tests/test_evaluator_layout.py runner:tests/test_contact.py runner:tests/test_proximity_events.py runner:tests/test_run_records.py runner:tests/test_challenge_summary.py runner:tests/test_navapi_calibration.py runner:tests/test_link.py runner:tests/test_navapi_clock.py runner:tests/test_navapi_end.py runner:tests/test_no_navigator.py runner:tests/test_third_kind.py runner:tests/test_measure.py runfile:tests/test_linkcheck.py runfile:tests/test_retention.py runfile:tests/test_dashboard.py runfile:tests/test_build.py runner:tests/test_build_record.py runner:tests/test_scenarios.py runner:tests/test_mine.py runner:tests/test_pool.py runner:tests/test_dataset.py runner:tests/test_evaluation_tag.py runner:tests/test_private_host.py runner:tests/test_evaluation_run.py runner:tests/test_evaluation_goal.py runner:tests/test_evaluation_compare.py runner:tests/test_lego_commands.py missions:tests/test_goals.py missions:tests/test_planner.py navcore:tests/test_import.py navcore:tests/test_guards.py navcore:tests/test_memory.py navcore:tests/test_side_drops.py navcore:tests/test_pivot.py navcore:tests/test_rest.py navcore:tests/test_map_optional.py navcore:tests/test_mapsource.py navcore:tests/test_prior_map.py navcore:tests/test_capability_keys.py navcore:tests/test_universal_keys.py legoconnect:tests/test_import.py legoconnect:tests/test_convert.py legoconnect:tests/test_profile_only.py legoconnect:tests/test_state.py runfile:tests/test_ev3_profiles.py runfile:tests/test_jsonrpc.py runfile:tests/test_jsonrpc_client.py runfile:tests/test_versions.py runner:tests/test_rpc_replies.py runfile:tests/test_navschema.py runfile:tests/test_range_frame.py navcore:tests/test_runlog.py navcore:tests/test_leg_plan.py navcore:tests/test_ticks_rows.py
sync-libs: ## Create/refresh each library's own venv from its lock (libs/runfile, simhost, gate, gateserver, missions, navcore, legoconnect, runner)
	@for d in runfile simhost gate gateserver missions navcore legoconnect runner; do (cd libs/$$d && uv sync --frozen --quiet) || exit 1; done; echo "sync-libs PASS"

test-libs: sync-libs ## The libraries' own tests, each in its own environment (no robot installed)
	@fail=0; for t in $(LIBS_TESTS); do d=$${t%%:*}; f=$${t#*:}; log=$$(mktemp); \
	  if (cd libs/$$d && uv run --frozen python $$f) >$$log 2>&1; then echo "PASS libs/$$d/$$f"; \
	  else echo "FAIL libs/$$d/$$f"; cat $$log; fail=1; fi; rm -f $$log; \
	done; [ $$fail = 0 ] && echo "test-libs PASS" || { echo "test-libs FAIL"; exit 1; }

.PHONY: navigator-schema
navigator-schema: ## Write the navigator API's JSON Schema (libs/runfile/src/runfile/schemas/navigator-api-<contract>.json) from runfile.navschema; run it after changing navcontract.py or navschema.py (test-libs fails while the file differs)
	@cd libs/runfile && uv sync --frozen --quiet && uv run --frozen python -m runfile.navschema --write

.PHONY: test-sensor test-workshop
test-sensor: ## The sensor reader (libs/sensor, ADR-0042): drivers as plug-ins, the conformance kit, stats, the control seam and the Foxglove face, against a fake device (no camera)
	@cd libs/sensor && uv sync --frozen --quiet && log=$$(mktemp) && if uv run --frozen python -m unittest discover -s tests >$$log 2>&1; \
	  then tail -1 $$log; rm -f $$log; echo "test-sensor PASS"; else cat $$log; rm -f $$log; echo "test-sensor FAIL"; exit 1; fi

test-workshop: ## The Workshop (apps/workshop, PRD-007): the sensor pages in sensors/ and a units file, validated
	@cd apps/workshop && uv sync --frozen --quiet && log=$$(mktemp) && if uv run --frozen python -m unittest discover -s tests >$$log 2>&1; \
	  then tail -1 $$log; rm -f $$log; echo "test-workshop PASS"; else cat $$log; rm -f $$log; echo "test-workshop FAIL"; exit 1; fi

.PHONY: test-viewer-pages
test-viewer-pages: sync-observatory ## The sensor viewer's page (libs/web/viewer, ADR-0042) in headless Chromium: a reader over the fake device and `outpost-sensor view`, the draw rules counted; the Observatory's Playwright and OBSERVATORY_CHROMIUM; in `ci`, run by the pages job
	@cd libs/sensor && uv sync --frozen --quiet && cd ../../$(OBSERVATORY_DIR) && log=$$(mktemp) && if uv run --frozen python $(abspath libs/sensor/tests/test_viewer_page.py) >$$log 2>&1; \
	  then echo "$$(grep -c '^PASS' $$log) checks"; tail -1 $$log; rm -f $$log; echo "test-viewer-pages PASS"; else cat $$log; rm -f $$log; echo "test-viewer-pages FAIL"; exit 1; fi

.PHONY: test-viewer-run-real
test-viewer-run-real: sync-observatory ## The sensor viewer's run source against the REAL Observatory seek path (step 5b), not the stand-in: the Observatory's seek fixture, `observatory serve` on a free port, a same-origin front forwarding /api/v1 unchanged, headless Chromium; TMPDIR names the scratch folder; in `ci`, run by the pages job (the operator, 2026-12-17), not in `ci-fast`
	@cd libs/sensor && uv sync --frozen --quiet && cd ../../$(OBSERVATORY_DIR) && log=$$(mktemp) && if uv run --frozen python $(abspath libs/sensor/tests/test_viewer_run_real.py) >$$log 2>&1; \
	  then echo "$$(grep -c '^PASS' $$log) checks"; tail -1 $$log; rm -f $$log; echo "test-viewer-run-real PASS"; else cat $$log; rm -f $$log; echo "test-viewer-run-real FAIL"; exit 1; fi

.PHONY: test-workshop-pages
test-workshop-pages: sync-observatory ## The Workshop's pages (apps/workshop, V4a) in headless Chromium: `outpost-workshop serve` over a temporary sensors folder and units file and a reader over the fake device; both themes, 390 px, no console error; the Observatory's Playwright and OBSERVATORY_CHROMIUM; in `ci`, run by the pages job
	@cd libs/sensor && uv sync --frozen --quiet && cd ../../apps/workshop && uv sync --frozen --quiet && cd ../../$(OBSERVATORY_DIR) && log=$$(mktemp) && if uv run --frozen python $(abspath apps/workshop/tests/test_workshop_pages.py) >$$log 2>&1; \
	  then echo "$$(grep -c '^PASS' $$log) checks"; tail -1 $$log; rm -f $$log; echo "test-workshop-pages PASS"; else cat $$log; rm -f $$log; echo "test-workshop-pages FAIL"; exit 1; fi

test-web: ## The shared web library (libs/web, RFC-0024): one token file no app declares again, one three.js (standard library only; its pages' tests are the two apps')
	@for t in libs/web/tests/test_*.py; do log=$$(mktemp); $(PYTHON) $$t >$$log 2>&1 && echo "PASS $$t" \
	  || { cat $$log; rm -f $$log; echo "test-web FAIL $$t"; exit 1; }; rm -f $$log; done
	@echo "test-web PASS"

sync-observatory: ## Create/refresh the Observatory's venv from its lock (uv, with Playwright)
	@cd $(OBSERVATORY_DIR) && uv sync --frozen && echo "sync-observatory PASS"

.PHONY: lint
lint: ## Byte-compile every Python file of every project
	@$(PYTHON) -m compileall -q $(GATE_DIR)/src $(GATE_APP_DIR)/scripts $(GATE_DIR)/tests $(GATE_BRICK_DIR) \
	  robots/duck/src robots/duck/tests robots/duck/sim $(OBSERVATORY_DIR)/src $(OBSERVATORY_DIR)/tests \
	  $(MISSION_CONTROL_DIR)/src $(MISSION_CONTROL_DIR)/tests libs/runfile/src libs/gate/src libs/gateserver/src libs/gateserver/tests libs/mujoco/src libs/mujoco/tests libs/missions/src libs/missions/tests libs/navcore/src libs/navcore/tests libs/legoconnect/src libs/legoconnect/tests libs/worldmodel/src libs/runner/src libs/runner/tests libs/simhost/src libs/simhost/tests scripts >/dev/null \
	  || { echo "lint FAIL: Python does not compile"; exit 1; }
	@uv run --no-project --quiet --with pyyaml python scripts/check_workflows.py \
	  || { echo "lint FAIL: a GitHub workflow does not parse"; exit 1; }
	@$(MAKE) --no-print-directory check-boundaries
	@log=$$(mktemp); $(PYTHON) scripts/test_check_web_paths.py >$$log 2>&1 \
	  && rm -f $$log || { cat $$log; rm -f $$log; echo "lint FAIL: the relative-paths guard's self-test"; exit 1; }
	@$(PYTHON) scripts/check_web_paths.py || { echo "lint FAIL: a web path starts at the root; every path in the apps' pages is relative (the operator's rule of 2026-12-16)"; exit 1; }
	@log=$$(mktemp); $(PYTHON) scripts/test_check_test_tmp.py >$$log 2>&1 \
	  && rm -f $$log || { cat $$log; rm -f $$log; echo "lint FAIL: the tests' temp-folder guard's self-test"; exit 1; }
	@log=$$(mktemp); $(PYTHON) scripts/test_check_profile_sources.py >$$log 2>&1 \
	  && rm -f $$log || { cat $$log; rm -f $$log; echo "lint FAIL: the profile-sources inventory's self-test (report mode; step 7 makes it a guard)"; exit 1; }
	@log=$$(mktemp); $(PYTHON) scripts/test_check_notice_pins.py >$$log 2>&1 \
	  && rm -f $$log || { cat $$log; rm -f $$log; echo "lint FAIL: the duck NOTICE-against-pins check's self-test"; exit 1; }
	@$(PYTHON) scripts/check_notice_pins.py || { echo "lint FAIL: robots/duck/NOTICE.md names a Pollen commit that robots/duck/sim/pollen-pins.json does not pin (or not the pinned one)"; exit 1; }
	@$(PYTHON) scripts/check_test_tmp.py || { echo "lint FAIL: a test names a path under /tmp, or the Makefile's TMPDIR is not on the disk (temp files never under /tmp on this machine; mark a line that must name it with '# tmp-ok: why')"; exit 1; }
	@echo "lint PASS"

.PHONY: check-boundaries
check-boundaries: ## Which package may import which (RFC-0018): scripts/check_boundaries.py and its self-test; and that no Mission Control test starts a stack itself (scripts/check_test_stacks.py); and that no old name came in (scripts/check_names.py, ADR-0041); part of lint
	@log=$$(mktemp); $(PYTHON) scripts/test_check_boundaries.py >$$log 2>&1 \
	  && rm -f $$log || { cat $$log; rm -f $$log; echo "check-boundaries FAIL: the checker's self-test"; exit 1; }
	@$(PYTHON) scripts/check_boundaries.py || { echo "check-boundaries FAIL: a package imports one it may not (RFC-0018 section 10)"; exit 1; }
	@log=$$(mktemp); $(PYTHON) scripts/test_check_test_stacks.py >$$log 2>&1 \
	  && rm -f $$log || { cat $$log; rm -f $$log; echo "check-boundaries FAIL: the test-stacks checker's self-test"; exit 1; }
	@$(PYTHON) scripts/check_test_stacks.py || { echo "check-boundaries FAIL: a Mission Control test starts a gate, a referee, a connector or a simulator itself (ADR-0040 decision 7)"; exit 1; }
	@log=$$(mktemp); $(PYTHON) scripts/test_check_names.py >$$log 2>&1 \
	  && rm -f $$log || { cat $$log; rm -f $$log; echo "check-boundaries FAIL: the names guard's self-test"; exit 1; }
	@$(PYTHON) scripts/check_names.py || { echo "check-boundaries FAIL: an old name (ROBOTICS_LAB_, NXT_LAB_, MINIVIEW_, lab, a robot's name in a command) came in (ADR-0041 decisions 2 and 6)"; exit 1; }
	@log=$$(mktemp); $(PYTHON) scripts/test_pre_commit.py >$$log 2>&1 \
	  && rm -f $$log || { cat $$log; rm -f $$log; echo "check-boundaries FAIL: the pre-commit hook's self-test"; exit 1; }
	@echo "check-boundaries PASS"

# One line per test file: PASS, or FAIL with its output. $(1) the project dir, $(2) the test files.
# OUTPOST_INSTALLATION names a file that does not exist: the tests see CI's machine (no installation), never the operator's
# ~/.config/outpost/installation.json (2026-12-15: test-robot ROBOT=duck failed once that file registered three robots). A test that needs one writes its own.
define run_tests
	@fail=0; for t in $(2); do \
	  log=$$(mktemp); \
	  if (cd $(1) && OUTPOST_INSTALLATION=/nonexistent/outpost-installation.json uv run --frozen $(3) python $$t) >$$log 2>&1; then echo "PASS $(1)/$$t"; \
	  else echo "FAIL $(1)/$$t"; cat $$log; fail=1; fi; rm -f $$log; \
	done; exit $$fail
endef

ROBOT_TESTS          := tests/test_lighten.py tests/test_nav.py tests/test_payload_replies.py tests/test_model_check.py tests/test_frames.py tests/test_recovery.py tests/test_rest.py tests/test_constants.py tests/test_record.py tests/test_explore.py tests/test_explore_hazards.py tests/test_cliff.py tests/test_probe_imports.py tests/test_step_check.py \
                       tests/test_world.py tests/test_miniview.py tests/test_replay.py tests/test_capture_duck.py tests/test_capture_goto.py tests/test_challenge.py tests/test_side_drops.py \
                       tests/test_world_model.py tests/test_stuck.py tests/test_progress.py tests/test_narrow.py tests/test_site.py tests/test_guardrails.py tests/test_profile.py tests/test_plugins.py tests/test_anomaly.py tests/test_goals.py tests/test_probe_rows.py tests/test_pace.py tests/test_payload.py tests/test_camera_server.py tests/test_nav_server.py tests/test_forget_replay.py tests/test_registration_file.py tests/test_contract.py tests/test_scene_layout.py tests/test_body.py tests/test_calibration.py tests/test_depth_impair.py tests/test_run_identity.py tests/test_local_controller.py tests/test_plugin_sets.py tests/test_plugin_direction.py tests/test_contacts_clock.py tests/test_stand_memory.py tests/test_sweep_guard.py tests/test_stop_guards.py tests/test_drop_memory.py tests/test_pivot_rest.py tests/test_small_modules.py tests/test_navigator_scenarios.py tests/test_navigator_construction.py tests/test_navigator_kit.py tests/test_navigator_rules.py tests/test_explorer_scenarios.py tests/test_server_goals.py tests/test_payload_goals.py tests/test_server_defaults.py tests/test_resolved_numbers.py tests/test_run_shape.py
OBSERVATORY_TESTS       := tests/test_tools.py tests/test_env.py tests/test_duck_adapter.py tests/test_query.py tests/test_mcapio.py tests/test_reading.py \
                       tests/test_index.py tests/test_review2.py tests/test_server.py tests/test_nxt.py tests/test_depth_frames.py tests/test_range_frames.py \
                       tests/test_kinematics.py tests/test_render_service.py tests/test_robots.py tests/test_ldraw.py \
                       tests/test_semantic.py tests/test_video_semantic.py tests/test_anomalies.py tests/test_clearance.py tests/test_clearance_route.py tests/test_tightest_route.py tests/test_found_route.py tests/test_stream_routes.py tests/test_control_proxy.py tests/test_archive.py tests/test_mcp.py
OBSERVATORY_PAGE_TESTS   := tests/test_live_page.py tests/test_store_page.py tests/test_ui.py tests/test_nxt_pages.py tests/test_replay_pages.py tests/test_export_pages.py tests/test_explore_pages.py tests/test_eye_pages.py tests/test_clearance_pages.py tests/test_found_pages.py tests/test_evaluated_pages.py tests/test_problems_pages.py tests/test_event_lanes_pages.py \
                       tests/test_semantic_pages.py tests/test_realrun_pages.py tests/test_render_work_pages.py tests/test_palette_verbs_pages.py tests/test_anomaly_pages.py tests/test_body_pages.py tests/test_body_truth_pages.py tests/test_look_ui_pages.py tests/test_look_time_pages.py tests/test_look_shell_pages.py tests/test_look_confirm_pages.py tests/test_look_3d_pages.py tests/test_look_palette_pages.py tests/test_look_signals_pages.py tests/test_look_layout_pages.py tests/test_look_evidence_pages.py tests/test_look_verbs_pages.py tests/test_look_lanes_pages.py tests/test_boot_helper.py tests/test_decision_values_pages.py tests/test_label_declutter_pages.py tests/test_footprint_marker_pages.py tests/test_phone_top_pages.py tests/test_prefix_pages.py

CONTROL_TESTS       := tests/test_site_cli.py tests/test_geometry.py tests/test_lego_record_takeover.py tests/test_scratch_root.py tests/test_goals.py tests/test_vocabulary.py tests/test_sites.py tests/test_floor_plan.py tests/test_api_floor_plan.py tests/test_site_maps_migration.py tests/test_fake.py tests/test_core.py tests/test_api.py tests/test_api_site_maps.py tests/test_run_map.py tests/test_placement.py tests/test_mcp.py tests/test_duck_adapter.py tests/test_teams.py tests/test_planner.py tests/test_planning.py tests/test_characterise_missions.py tests/test_tokens.py tests/test_nxt_adapter.py tests/test_ev3_adapter.py tests/test_adapter_contract.py tests/test_nxt_registered.py tests/test_environments.py tests/test_environments_down.py tests/test_readers_api.py tests/test_offline_routes.py tests/test_nxt_facts_sim.py tests/test_robotfile.py tests/test_profile_api.py tests/test_calibration_api.py tests/test_sim_first.py tests/test_duck_real.py tests/test_telemetry.py tests/test_telemetry_hook.py tests/test_cancel_unsent.py tests/test_cancel_bounded.py tests/test_tick_stall.py tests/test_ev3_facts_sim.py tests/test_unreadable_robot.py tests/test_wait_still.py tests/test_profile_resolved.py

.PHONY: test-mission-control test-observatory test-observatory-pages
test-mission-control: sync-mission-control sync-gate sync-libs ## Mission Control against the fake robot: rules, store, core, the HTTP API and its event stream
	$(call run_tests,$(MISSION_CONTROL_DIR),$(CONTROL_TESTS),)
	@echo "test-mission-control PASS"

.PHONY: test-runner-sim
test-runner-sim: sync-libs sync-gate ## The runner and the NXT's and the EV3's navigators end to end on MuJoCo (RFC-0038 steps 10 and 11): the scene mode and a prior map judged by the simulator's truth, the free box refused, the truth guard, the run read as the Observatory reads it; a reader's recording (libs/sensor's fake device, run as a program) merged into the official run (VIEWER-PLATFORM-PLAN step 2); on free loopback ports, taking the simulator lock itself (outpost_host); the goal as Mission Control sends it is sim-core-goals
	@(cd libs/sensor && uv sync --frozen --quiet) || exit 1
	@for t in test_nxt_navigator_sim test_ev3_navigator_sim test_part_fake_reader; do \
	  log=$$(mktemp); \
	  if (cd libs/runner && uv run --frozen python tests/$$t.py) >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS libs/runner/tests/$$t.py"; \
	  else echo "FAIL libs/runner/tests/$$t.py"; cat $$log; rm -f $$log; echo "test-runner-sim FAIL"; exit 1; fi; rm -f $$log; \
	done
	@echo "test-runner-sim PASS"

.PHONY: test-floor-plan-sim
test-floor-plan-sim: sync-mission-control sync-gate sync-libs sync-observatory ## RFC-0040 S4's acceptance, on the core path (ADR-0040 decision 7): the host service brings nxt-shooterbot up in mujoco, the simulated apartment's floor plan is imported by hand in the page, a goal is planned on it as a prior map, the run read in the Observatory (MuJoCo, so under the simulator lock, which this target takes)
	@log=$$(mktemp); if (cd $(MISSION_CONTROL_DIR) && $(SIM_LOCK) -- uv run --frozen python tests/test_floor_plan_sim.py) >$$log 2>&1; then cat $$log; rm -f $$log; echo "test-floor-plan-sim PASS"; \
	  else cat $$log; rm -f $$log; echo "test-floor-plan-sim FAIL"; exit 1; fi

.PHONY: telemetry-send-check
telemetry-send-check: sync-mission-control ## Send one metric, span and log to the real Victoria stack and poll until each arrives (needs the tailnet; not in CI)
	@cd $(MISSION_CONTROL_DIR) && uv run --frozen python ../../scripts/telemetry_send_check.py

.PHONY: grafana-dry grafana-import
grafana-dry: ## What grafana-import would post (the dashboard, folder robotics-lab, overwrite): no network, no token
	@$(PYTHON) scripts/grafana_import.py --dry-run
grafana-import: ## POST dashboards/robotics-lab-live.json to $$GRAFANA_HTTP_URL with $$GRAFANA_API_TOKEN (both from the environment only)
	@$(PYTHON) scripts/grafana_import.py

test-observatory: sync-observatory ## the Observatory: adapter, queries, MCAP, the API and live service
	$(call run_tests,$(OBSERVATORY_DIR),$(OBSERVATORY_TESTS),)
	@echo "test-observatory PASS"

test-observatory-pages: sync-observatory ## the Observatory's page in headless Chromium (OBSERVATORY_CHROMIUM, else Playwright's)
	$(call run_tests,$(OBSERVATORY_DIR),$(OBSERVATORY_PAGE_TESTS),)
	@echo "test-observatory-pages PASS"

.PHONY: test-mission-control-pages
test-mission-control-pages: sync-observatory sync-mission-control sync-gate sync-libs ## Mission Control's page in headless Chromium at phone and desktop width, light and dark (the Observatory's Playwright and OBSERVATORY_CHROMIUM; control has no browser dependency; the floor plan test starts Mission Control in its own environment, where Pillow is)
	@for t in test_page test_robot_page test_settings_page test_calibration_page test_body_page test_body_parts_page test_body_duck_page test_nxt_page test_one_origin_page test_look_page test_page_review test_page_objects test_page_gaps test_page_polish test_page_fleet test_page_mc_gaps test_ev3_page test_maps_page test_floor_plan_page test_environments_page test_camera_page test_offline_page; do log=$$(mktemp); lock=; [ "$$t" = test_nxt_page ] && lock="$(SIM_LOCK) --"; \
	  if (cd $(OBSERVATORY_DIR) && PYTHONPATH=$(abspath $(MISSION_CONTROL_DIR))/src:$(abspath libs/gate)/src:$(abspath libs/missions)/src $$lock uv run --frozen python $(abspath $(MISSION_CONTROL_DIR))/tests/$$t.py) >$$log 2>&1; then if grep -q "^SKIP" $$log; then grep "^SKIP" $$log; else echo "PASS $(MISSION_CONTROL_DIR)/tests/$$t.py"; fi; \
	  else echo "FAIL $(MISSION_CONTROL_DIR)/tests/$$t.py"; cat $$log; rm -f $$log; exit 1; fi; rm -f $$log; done
	@echo "test-mission-control-pages PASS"

.PHONY: test-gate-pages
test-gate-pages: sync-observatory sync-gate ## nxt-web's page takes, keeps and gives back the control lock, in headless Chromium against nxt-web --fake (the Observatory's Playwright; never a real brick)
	@log=$$(mktemp); \
	  if (cd $(OBSERVATORY_DIR) && uv run --frozen python $(abspath $(GATE_DIR))/tests/test_page_lock.py) >$$log 2>&1; then echo "PASS $(GATE_DIR)/tests/test_page_lock.py"; \
	  else echo "FAIL $(GATE_DIR)/tests/test_page_lock.py"; cat $$log; rm -f $$log; exit 1; fi; rm -f $$log
	@echo "test-gate-pages PASS"

.PHONY: test-gate
test-gate: sync-gate ## The gate programs against simulated bricks (never moves a real robot): ROBOT=nxt-shooterbot (the default) the NXT's gate and web UI, ROBOT=ev3-base the EV3's gate program (apps/ev3-gate) against its fake hardware and on MuJoCo hardware where the meshes are built: the lease, the 0.6 s deadman, the 15 cm stop, the Python 3.5 syntax, the shared server it carries equal to libs/gateserver's, the constants against robotgate and runfile (no brick, loopback only)
ifeq ($(ROBOT),ev3-base)
	@for t in test_py35_syntax test_vendored_gate test_constants test_ev3dev_sysfs test_gate test_truth_token test_sim_mujoco; do log=$$(mktemp); \
	  if $(GATE_PY) $(GATE_BRICK_DIR)/tests/$$t.py >$$log 2>&1; then echo "PASS $(GATE_BRICK_DIR)/tests/$$t.py"; \
	  else echo "FAIL $(GATE_BRICK_DIR)/tests/$$t.py"; cat $$log; rm -f $$log; echo "test-gate FAIL"; exit 1; fi; rm -f $$log; done
else
	@for t in test_deadman test_config test_recorder_v2 test_recorder_stall test_recorder_sim test_lock test_gate_socket test_truth_token test_sim test_sim_mujoco test_web_smoke; do log=$$(mktemp); \
	  if $(GATE_PY) $(GATE_DIR)/tests/$$t.py >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS robots/nxt-shooterbot/tests/$$t.py"; \
	  else echo "FAIL robots/nxt-shooterbot/tests/$$t.py"; cat $$log; rm -f $$log; echo "test-gate FAIL"; exit 1; fi; rm -f $$log; done
endif
	@echo "test-gate PASS"

LEGO_TESTS := tests/test_diffdrive.py tests/test_range1d.py tests/test_range_memory.py tests/test_range_memory_ev3.py tests/test_capture_pose.py tests/test_capture_replay.py tests/test_capture_profiles.py tests/test_dead_reckoning.py tests/test_plugin_sets.py tests/test_plugin_load.py tests/test_core_nxt.py tests/test_prior_goal.py tests/test_hello_senses.py tests/test_generic.py

.PHONY: test-robot
test-robot: sync-libs sync-gate $(if $(filter duck,$(ROBOT)),sync-robots) ## A robot's own tests, no real robot: ROBOT=duck its navigator and tools (robots/duck/tests, no simulator); ROBOT=nxt-shooterbot or ev3-base the LEGO robots' capability plugins in navcore.plugins (RFC-0038 steps 9 and 7a), each on numbers, the NXT and EV3 sets against navcore's Protocols, and the NXT's set in front of outpost-connect and outpost-gate --env mujoco on free loopback ports (no duck, no brick)
ifeq ($(ROBOT),duck)
	$(call run_tests,robots/duck,$(ROBOT_TESTS),)
else
	$(call run_tests,libs/navcore,$(LEGO_TESTS),)
	@log=$$(mktemp); \
	  if (cd libs/navcore && OUTPOST_GATE=$(abspath $(GATE_DIR))/.venv/bin/outpost-gate OUTPOST_CONNECT=$(abspath libs/legoconnect)/.venv/bin/outpost-connect uv run --frozen python tests/test_nxt_sim.py) >$$log 2>&1; then echo "PASS libs/navcore/tests/test_nxt_sim.py"; \
	  else echo "FAIL libs/navcore/tests/test_nxt_sim.py"; cat $$log; rm -f $$log; echo "test-robot FAIL"; exit 1; fi; rm -f $$log
	@log=$$(mktemp); \
	  if (cd libs/navcore && OUTPOST_GATE=$(abspath $(GATE_DIR))/.venv/bin/outpost-gate OUTPOST_CONNECT=$(abspath libs/legoconnect)/.venv/bin/outpost-connect uv run --frozen python tests/test_prior_sim.py) >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS libs/navcore/tests/test_prior_sim.py"; \
	  else echo "FAIL libs/navcore/tests/test_prior_sim.py"; cat $$log; rm -f $$log; echo "test-robot FAIL"; exit 1; fi; rm -f $$log
	@log=$$(mktemp); \
	  if (cd libs/navcore && OUTPOST_GATE=$(abspath $(GATE_DIR))/.venv/bin/outpost-gate OUTPOST_CONNECT=$(abspath libs/legoconnect)/.venv/bin/outpost-connect uv run --frozen python tests/test_scene_sim.py) >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS libs/navcore/tests/test_scene_sim.py"; \
	  else echo "FAIL libs/navcore/tests/test_scene_sim.py"; cat $$log; rm -f $$log; echo "test-robot FAIL"; exit 1; fi; rm -f $$log
endif
	@echo "test-robot PASS"

.PHONY: test-connect
test-connect: sync-libs sync-gate ## The LEGO connector (RFC-0038 section 3.4) in front of nxt-web --sim and of the EV3 gate, both on MuJoCo (tacho, ports, gyro heading), on free loopback ports: states, a move, the 15 cm stop, the deadman, the lease, a new epoch (no simulator of the duck, no brick; uses nxt-web's venv for the gate)
	@log=$$(mktemp); \
	  if (cd libs/legoconnect && OUTPOST_GATE=$(abspath $(GATE_DIR))/.venv/bin/outpost-gate uv run --frozen python tests/test_nxt_sim.py) >$$log 2>&1; then echo "PASS libs/legoconnect/tests/test_nxt_sim.py"; \
	  else echo "FAIL libs/legoconnect/tests/test_nxt_sim.py"; cat $$log; rm -f $$log; echo "test-connect FAIL"; exit 1; fi; rm -f $$log
	@log=$$(mktemp); \
	  if (cd libs/legoconnect && GATE_PY=$(abspath $(GATE_DIR))/.venv/bin/python uv run --frozen python tests/test_ev3_sim.py) >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS libs/legoconnect/tests/test_ev3_sim.py"; \
	  else echo "FAIL libs/legoconnect/tests/test_ev3_sim.py"; cat $$log; rm -f $$log; echo "test-connect FAIL"; exit 1; fi; rm -f $$log
	@echo "test-connect PASS"

.PHONY: test-host
test-host: sync-libs sync-gate ## The NXT host kinds start the LEGO connector in front of nxt-web (RFC-0038 step 9b), and the EV3's in front of its gate on MuJoCo (step 11): after a reset a live robot socket answers hello and a depth socket streams range.frame; the host service starts the temporary fake sensor reader a registration switches on, adopts and stops it (libs/simhost/tests/test_reader.py: libs/sensor's fake device as a program, VIEWER-PLATFORM-PLAN step 3), on MuJoCo (the meshes: make ldraw-fetch build-robot ROBOT=lego); down leaves no process and no socket (free loopback ports; no duck, no brick)
	@log=$$(mktemp); \
	  if (cd libs/simhost && uv run --frozen python tests/test_nxt_connector.py) >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS libs/simhost/tests/test_nxt_connector.py"; \
	  else echo "FAIL libs/simhost/tests/test_nxt_connector.py"; cat $$log; rm -f $$log; echo "test-host FAIL"; exit 1; fi; rm -f $$log
	@log=$$(mktemp); \
	  if (cd libs/simhost && uv run --frozen python tests/test_ev3_connector.py) >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS libs/simhost/tests/test_ev3_connector.py"; \
	  else echo "FAIL libs/simhost/tests/test_ev3_connector.py"; cat $$log; rm -f $$log; echo "test-host FAIL"; exit 1; fi; rm -f $$log
	@(cd libs/sensor && uv sync --frozen --quiet) || exit 1
	@log=$$(mktemp); \
	  if (cd libs/simhost && uv run --frozen python tests/test_reader.py) >$$log 2>&1; then grep -E "^SKIP" $$log || true; echo "PASS libs/simhost/tests/test_reader.py"; \
	  else echo "FAIL libs/simhost/tests/test_reader.py"; cat $$log; rm -f $$log; echo "test-host FAIL"; exit 1; fi; rm -f $$log
	@echo "test-host PASS"

.PHONY: test-gate-mutants
test-gate-mutants: sync-gate ## NOT in CI (about 40 s): the EV3 gate's safety rules each removed in a copy of the program; every mutant must be killed by a test
	@$(GATE_PY) $(GATE_BRICK_DIR)/tests/run_mutants.py && echo "test-gate-mutants PASS" || { echo "test-gate-mutants FAIL"; exit 1; }

.PHONY: build-brick-programs
build-brick-programs: ## Compile every NXC program for the brick (nbc in Docker) into apps/nxt-web/build/
	@for p in $(GATE_APP_DIR)/programs/*.nxc; do $(GATE_APP_DIR)/scripts/nxc.sh $$p; done
	@echo "build-brick-programs PASS"

.PHONY: test-integration
test-integration: build-gate-image ## The packaged image: start it with the simulated brick, check it answers
	@mv=$$(mktemp -d); st=$$(mktemp); chmod 755 $$mv; \
	  cid=$$(docker run -d --rm -p 127.0.0.1::8000 -v $$mv:/observatory -e OBSERVATORY_DATA=/observatory -e OUTPOST_DATA_OWNER=$${OUTPOST_TEST_OWNER-$$(id -u):$$(id -g)} \
	    $(GATE_IMAGE) outpost-gate --robot nxt-shooterbot --fake --bind 127.0.0.1:8001 --page 0.0.0.0:8000); \
	  trap 'docker stop $$cid >/dev/null; docker run --rm -v $$mv:/d $(GATE_IMAGE) rm -rf /d/runs; rm -rf $$mv; rm -f $$st' EXIT; \
	  port=$$(docker port $$cid 8000/tcp | head -1 | sed 's/.*://'); \
	  for i in $$(seq 1 40); do curl -fs -m 2 http://127.0.0.1:$$port/api/status >$$st && break; sleep 0.25; done; \
	  grep -q '"connected": true' $$st && grep -q '"link": "fake"' $$st \
	    && echo "PASS image answers: $$(cat $$st | head -c 120)" \
	    || { echo "FAIL image did not answer as expected"; cat $$st 2>/dev/null; docker logs $$cid; exit 1; }; \
	  curl -fs -m 5 -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:$$port/api/record/start >/dev/null \
	    && for i in $$(seq 1 60); do curl -fs -m 2 http://127.0.0.1:$$port/api/status | grep -Eq '"rows": [3-9]' && break; sleep 0.25; done \
	    && curl -fs -m 5 -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:$$port/api/record/stop >/dev/null \
	    && curl -fs -m 5 http://127.0.0.1:$$port/api/runs | grep -Eq '"mcap": "run-[0-9-]+\.mcap"' \
	    && echo "PASS image records a recording as an Observatory run (its .mcap is listed)" \
	    || { echo "FAIL image did not record an Observatory run"; docker logs $$cid; exit 1; }; \
	  others=$$(find $$mv -mindepth 1 ! -user $$(id -u) -printf '%u %p\n'); n=$$(find $$mv -mindepth 1 | wc -l); \
	  test $$n -gt 0 && test -z "$$others" && echo "PASS the run it wrote into a host folder is the host user's, not root's ($$n paths)" \
	    || { echo "FAIL files the image wrote into a host folder belong to someone else (ADR-0013):"; echo "$$others"; exit 1; }
	@echo "test-integration PASS"

.PHONY: test-run-compat
test-run-compat: sync-observatory sync-robots ## A run opens fully in Rerun and the Observatory (ADR-0007 Compatibility): explore9 and an NXT run imported, checked in each; Lichtblick's checks are skipped unless COMPAT_LICHTBLICK=1
	$(call run_tests,$(OBSERVATORY_DIR),tests/test_run_compat.py,)
	@echo "test-run-compat PASS"

.PHONY: perf-observatory
perf-observatory: sync-observatory ## NOT in CI: replay robots/duck/runs/phase1-run18 at 20 Hz through the writer with both pages open; prints latency, bytes per page, lock hold time
	@cd $(OBSERVATORY_DIR) && uv run --frozen python perf/perf_viewer.py $(PERF_ARGS)

.PHONY: test-observatory-image
test-observatory-image: ## the Observatory's image: build it, run it with the data read only and the host's state folder (the one index) mounted writable, check what it serves and that it cannot write the data (ADR-0012)
	@docker build -q -f $(OBSERVATORY_DIR)/Dockerfile -t $(OBSERVATORY_IMAGE) . >/dev/null
	@data=$$(mktemp -d); idx=$$(mktemp -d); state=$$(mktemp -d); hl=$$(mktemp); mkdir -p $$data/runs $$data/scenes; \
	  (cd $(OBSERVATORY_DIR) && OBSERVATORY_INDEX=$$idx/host.sqlite uv run --frozen observatory --data $$data import tests/fixtures/explore9 --scene apartment >/dev/null) \
	    || { echo "FAIL could not import the fixture run on the host"; rm -rf $$data $$idx; exit 1; }; \
	  cid=$$(docker run -d --rm -p 127.0.0.1::8070 -v $$data/runs:/data/runs:ro -v $$data/scenes:/data/scenes:ro -v $$state:/index \
	    --user $$(id -u):$$(id -g) $(OBSERVATORY_IMAGE)); \
	  trap 'docker stop $$cid >/dev/null; rm -rf $$data $$idx $$state; rm -f $$hl' EXIT; \
	  port=$$(docker port $$cid 8070/tcp | head -1 | sed 's/.*://'); \
	  for i in $$(seq 1 60); do curl -fs -m 2 http://127.0.0.1:$$port/api/v1/health >$$hl && break; sleep 0.25; done; \
	  grep -q '"ok":true' $$hl \
	    && curl -fs -m 5 http://127.0.0.1:$$port/api/v1/scenes | grep -q '"format":2' \
	    && curl -fs -m 5 http://127.0.0.1:$$port/api/v1/runs | grep -q 'duck/apartment/explore9' \
	    && curl -fs -m 5 http://127.0.0.1:$$port/api/v1/runs/duck/apartment/explore9 | grep -q '"ticks":116' \
	    && curl -fs -m 5 http://127.0.0.1:$$port/web/three/ | grep -qi '<html' \
	    && curl -fs -m 5 http://127.0.0.1:$$port/web/shell/shell.js >/dev/null \
	    && curl -fs -m 5 http://127.0.0.1:$$port/lib/tokens.css | grep -q -- '--status-warn' \
	    && curl -fs -m 5 http://127.0.0.1:$$port/lib/vendor/three.module.js >/dev/null \
	    && curl -fs -m 5 http://127.0.0.1:$$port/lib/body/body.js >/dev/null \
	    && curl -fs -m 5 http://127.0.0.1:$$port/lib/fonts/fonts.css | grep -q 'woff2' \
	    && docker exec $$cid test -f /index/index.sqlite \
	    && mounts=$$(docker inspect -f '{{range .Mounts}}{{.Destination}}={{.RW}} {{end}}' $$cid) \
	    && echo "$$mounts" | grep -q '/data/runs=false' && echo "$$mounts" | grep -q '/data/scenes=false' && echo "$$mounts" | grep -q '/index=true' \
	    && ! docker exec $$cid sh -c 'touch /data/runs/x' 2>/dev/null \
	    && ! docker exec $$cid sh -c 'touch /data/scenes/x' 2>/dev/null \
	    && ! docker exec $$cid sh -c 'rm -rf /data/runs/duck' 2>/dev/null \
	    && test -d $$data/runs/duck \
	    && docker exec $$cid sh -c 'touch /index/probe && rm /index/probe' \
	    && test -f $$state/index.sqlite \
	    && echo "PASS Observatory image answers; the data mount is read only, the state folder (the index) is writable and shows on the host: $$(cat $$hl)" \
	    || { echo "FAIL Observatory image"; cat $$hl 2>/dev/null; docker logs $$cid; exit 1; }
	@echo "test-observatory-image PASS"

.PHONY: test-mission-control-image
test-mission-control-image: ## Mission Control's image: build it, run it with the fake robot's folder read only and a writable state folder, check /health and the page, the store on the host, and a clean stop (RFC-0014 section 3.13)
	@docker build -q -f $(MISSION_CONTROL_DIR)/Dockerfile -t $(MISSION_CONTROL_IMAGE) . >/dev/null
	@state=$$(mktemp -d); log=$$(mktemp); page=$$(mktemp); \
	  cid=$$(docker run -d --memory 512m -p 127.0.0.1::8060 -v $$PWD/$(MISSION_CONTROL_DIR)/robots.example:/config/robots:ro -v $$state:/state \
	    --user $$(id -u):$$(id -g) $(MISSION_CONTROL_IMAGE)); \
	  trap 'docker rm -f $$cid >/dev/null 2>&1; rm -rf $$state $$log $$page' EXIT; \
	  port=$$(docker port $$cid 8060/tcp | head -1 | sed 's/.*://'); \
	  for i in $$(seq 1 120); do curl -fs -m 2 http://127.0.0.1:$$port/api/v1/health >$$log && break; sleep 0.25; done; \
	  grep -q '"ok": *true' $$log \
	    && curl -fs -m 5 http://127.0.0.1:$$port/api/v1/robots | grep -q '"fake-1"' \
	    && curl -fs -m 5 http://127.0.0.1:$$port/ >$$page && grep -qi '<html' $$page \
	    && ! docker exec $$cid sh -c 'touch /config/robots/x' 2>/dev/null \
	    && docker stop -t 15 $$cid >/dev/null \
	    && test "$$(docker inspect -f '{{.State.ExitCode}}' $$cid)" = 0 \
	    && echo "PASS Mission Control image answers /health and serves the page with the fake robot, the robot folder is read only, and it stopped with exit 0: $$(cat $$log)" \
	    || { echo "FAIL Mission Control image"; cat $$log; docker logs $$cid; exit 1; }
	@echo "test-mission-control-image PASS"

# ---- Composite tiers ---------------------------------------------------------

.PHONY: ci-fast
ci-fast: lint test-deploy test-makefile test-libs test-sensor test-workshop test-connect test-host test-web test-mujoco test-gate test-observatory test-mission-control test-runner-sim ## What every push must pass (fast feedback): every project's unit tests
	@$(MAKE) --no-print-directory test-robot ROBOT=nxt-shooterbot
	@$(MAKE) --no-print-directory test-robot ROBOT=duck
	@$(MAKE) --no-print-directory test-gate ROBOT=ev3-base
	@echo "ci-fast PASS"

.PHONY: ci
ci: ci-fast test-observatory-pages test-viewer-pages test-viewer-run-real test-workshop-pages test-mission-control-pages test-floor-plan-sim test-gate-pages test-run-compat test-integration test-observatory-image test-mission-control-image build-brick-programs docs-lint docs-build ## What every merge must pass (full gate)
	@echo "ci PASS"

# ---- NXT: run and package ----------------------------------------------------

.PHONY: run-gate
run-gate: sync-gate ## Serve a LEGO robot's gate and its page on the real robot (ROBOT=nxt-shooterbot; GATE_PAGE, GATE_BIND: Mission Control's socket, GATE_LINK=auto|usb|bluetooth); FAKE=1 a simulated brick (no robot needed); recordings are live in the Observatory (OBSERVATORY_DATA)
	cd $(GATE_DIR) && exec .venv/bin/outpost-gate --robot $(ROBOT) --bind $(GATE_BIND) --page $(GATE_PAGE) $(if $(FAKE),--fake,--link $(GATE_LINK) --data $(OBSERVATORY_DATA))

.PHONY: build-gate-image
build-gate-image: ## Build the NXT web UI image (GATE_IMAGE); the context is the repository root (it installs libs/runfile too, ADR-0013)
	docker build -f $(GATE_APP_DIR)/Dockerfile -t $(GATE_IMAGE) .

.PHONY: sim-gate-scenarios
sim-gate-scenarios: sync-robots sync-libs ## NOT in CI: RFC-0017 step 3 on the real simulator: a second navigator refused, a killed one frees the robot, a frozen one refused after its lease (resets the simulator three times, ~6 min; nobody else may use it)
	cd robots/duck && $(SIM_LOCK) -- .venv/bin/python sim/probes/gate_scenarios.py

# The robot's scenario suite that follows the core path (ADR-0040 decision 7, C6): by hand through Mission Control's API on a running simulator.
SUITE_FILE = $(if $(filter savemap,$(SUITE)),sim_savemap.py,$(if $(filter duck,$(ROBOT)),sim_duck.py,$(if $(filter ev3-base,$(ROBOT)),sim_ev3.py,sim_nxt.py)))
.PHONY: test-core-path
test-core-path: sync-mission-control sync-observatory sync-libs $(if $(filter duck,$(ROBOT)),sync-robots,sync-gate) ## NOT in CI (ADR-0040 decision 11): the core path as an operator's session over HTTP only (the host service brings ROBOT up in ENV, Mission Control reports it, a goal with a start_pose places the simulator, the run has a verdict in the Observatory, the host service takes it down), then (NXT only) test_corepath_exit.py, that leaving a Stack leaves no program running, then the robot's scenario suite on the same simulator: the duck's (sim_duck.py: resets it ~45 s each time, ~15 min; SUITE=savemap runs RFC-0040 step S6 instead, ~10 min), the NXT's (sim_nxt.py: a wall, STOP, a takeover, the deadman, ~2 min) or the EV3's (sim_ev3.py: a wall, the deadman, a reset to the start pose, ~1 min; needs the LDraw meshes: make ldraw-fetch build-robot ROBOT=lego); ARGS="--only wall,stop" picks scenarios; nobody else may use the simulator (ROBOT=nxt-shooterbot ENV=mujoco; ROBOT=ev3-base ENV=mujoco; ROBOT=duck ENV=pollen)
	cd $(MISSION_CONTROL_DIR) && $(SIM_LOCK) -- sh -c 'uv run --frozen python tests/test_core_path.py --robot $(ROBOT) --env $(ENV) && $(if $(filter nxt-shooterbot,$(ROBOT)),uv run --frozen python tests/test_corepath_exit.py && )uv run --frozen python tests/$(SUITE_FILE) $(ARGS)'

LOAD_MAX ?= 8
.PHONY: test-evaluation
test-evaluation: sync-libs $(if $(filter duck,$(ROBOT)),sync-robots,sync-gate) ## NOT in CI (RFC-0045 Amendment 1): an evaluation of one seed of challenge 1 for ROBOT through `outpost-runner evaluation run` on a private host service started from this checkout, tagged, the run's record read, then compared with itself; refused above LOAD_MAX (default 8); ROBOT=nxt-shooterbot (MuJoCo, the default), ev3-base, or duck (Pollen's simulator: only when nobody else runs one)
	cd libs/runner && $(SIM_LOCK) -- uv run --frozen python tests/sim_evaluation.py --robot $(ROBOT) --load-max $(LOAD_MAX)

.PHONY: test-evaluation-goals
test-evaluation-goals: sync-libs sync-gate ## NOT in CI (RFC-0045 Amendment 2): one repeat of the NXT's door-gap goal item and one of the EV3's through `outpost-runner evaluation run`, each on its own private host service started from this checkout, tagged, the run's record read, compared with itself; MuJoCo only (no Pollen), refused above LOAD_MAX (default 8)
	cd libs/runner && $(SIM_LOCK) -- uv run --frozen python tests/sim_evaluation.py --robot nxt-shooterbot --kind goal --load-max $(LOAD_MAX)
	cd libs/runner && $(SIM_LOCK) -- uv run --frozen python tests/sim_evaluation.py --robot ev3-base --kind goal --load-max $(LOAD_MAX)

.PHONY: sim-core-goals
sim-core-goals: sync-mission-control sync-observatory sync-libs ## NOT in CI: the LEGO robots' goal runs on the core path over HTTP only: a goal with no map is refused with the runner's reason and a placement, map_mode scene runs to reached, judged by the simulator's truth and the Observatory (ROBOT=nxt-shooterbot or ev3-base, ENV=mujoco)
	cd $(MISSION_CONTROL_DIR) && $(SIM_LOCK) -- uv run --frozen python tests/sim_core_goals.py --robot $(ROBOT) --env $(ENV)

.PHONY: run-mission-control
run-mission-control: sync-mission-control ## Mission Control on 127.0.0.1:$(MISSION_CONTROL_PORT) in the foreground with the fake robot (apps/mission-control/robots.example), state in $(MISSION_CONTROL_STATE)
	@mkdir -p $(MISSION_CONTROL_STATE)
	cd $(MISSION_CONTROL_DIR) && exec uv run --frozen mission-control serve --robots robots.example --state $(MISSION_CONTROL_STATE) --bind 127.0.0.1:$(MISSION_CONTROL_PORT)

MISSION_CONTROL_ROBOTS ?= $(abspath $(MISSION_CONTROL_DIR)/robots.example)
MISSION_CONTROL_ENV     = MISSION_CONTROL_PORT=$(MISSION_CONTROL_PORT) MISSION_CONTROL_STATE_DIR=$(MISSION_CONTROL_STATE) MISSION_CONTROL_ROBOTS_DIR=$(MISSION_CONTROL_ROBOTS) MISSION_CONTROL_UID=$$(id -u) MISSION_CONTROL_GID=$$(id -g)

.PHONY: up-mission-control down-mission-control
up-mission-control: ## Mission Control in Docker on 127.0.0.1:$(MISSION_CONTROL_PORT): robot files from $(MISSION_CONTROL_ROBOTS) (the fake robot), state in $(MISSION_CONTROL_STATE); waits for the health check
	@mkdir -p $(MISSION_CONTROL_STATE)
	@$(MISSION_CONTROL_ENV) docker compose -f $(MISSION_CONTROL_DIR)/compose.yml up -d --build --wait \
	  && echo "mission-control at http://127.0.0.1:$(MISSION_CONTROL_PORT)/" \
	  || { echo "up-mission-control FAIL"; $(MISSION_CONTROL_ENV) docker compose -f $(MISSION_CONTROL_DIR)/compose.yml logs --tail 40; exit 1; }

down-mission-control: ## Stop and remove Mission Control's container (the state folder stays)
	@$(MISSION_CONTROL_ENV) docker compose -f $(MISSION_CONTROL_DIR)/compose.yml down

# The Observatory and Mission Control from the root compose file. Ports, state folders and image tags are variables so a second stack can
# run beside one already holding :8070 (make stack-up STACK_VIEWER_PORT=8170 STACK_CONTROL_PORT=8160 STACK_TAG=test STACK_VIEWER_STATE=... ).
STACK_VIEWER_PORT  ?= $(OBSERVATORY_PORT)
STACK_CONTROL_PORT ?= $(MISSION_CONTROL_PORT)
STACK_VIEWER_STATE ?= $(OBSERVATORY_STATE)
STACK_TAG          ?= local
STACK_ENV           = OBSERVATORY_PORT=$(STACK_VIEWER_PORT) OBSERVATORY_DATA=$(OBSERVATORY_DATA) OBSERVATORY_STATE=$(STACK_VIEWER_STATE) OBSERVATORY_IMAGE_TAG=$(STACK_TAG) \
	MISSION_CONTROL_PORT=$(STACK_CONTROL_PORT) MISSION_CONTROL_STATE_DIR=$(MISSION_CONTROL_STATE) MISSION_CONTROL_ROBOTS_DIR=$(MISSION_CONTROL_ROBOTS) MISSION_CONTROL_IMAGE_TAG=$(STACK_TAG) OBSERVATORY_CONTROL=http://mission-control:8060 \
	OBSERVATORY_UID=$$(id -u) OBSERVATORY_GID=$$(id -g) MISSION_CONTROL_UID=$$(id -u) MISSION_CONTROL_GID=$$(id -g)

.PHONY: stack-up stack-down
stack-up: ## The Observatory ($(STACK_VIEWER_PORT)) and Mission Control ($(STACK_CONTROL_PORT)) together from compose.yml, both on loopback, memory capped; waits for both health checks
	@mkdir -p $(OBSERVATORY_DATA)/runs $(OBSERVATORY_DATA)/scenes $(STACK_VIEWER_STATE) $(MISSION_CONTROL_STATE)
	@$(STACK_ENV) docker compose up -d --build --wait \
	  && echo "observatory at http://127.0.0.1:$(STACK_VIEWER_PORT)/  mission-control at http://127.0.0.1:$(STACK_CONTROL_PORT)/" \
	  || { echo "stack-up FAIL"; $(STACK_ENV) docker compose logs --tail 40; exit 1; }

stack-down: ## Stop and remove the stack's two containers (project robotics-lab); the state folders and the images stay
	@$(STACK_ENV) docker compose down

# The deployed platform (phase 5 item 4c, docs/wip/DEPLOY.md): a NAMED commit, built from `git archive` (not this checkout's files), the host network, the
# installation file's mounts, the Observatory proxying Mission Control at /control/, the solo Observatory project taken down, then a smoke. DEPLOY_ARGS passes
# flags on (--project, --viewer-port, --installation, --tokens, ...; scripts/deploy.py --help); the defaults are the deployed stack's.
.PHONY: deploy deploy-dry deploy-rollback deploy-smoke test-deploy sim-deployed
deploy: ## Deploy the commit COMMIT=<sha|ref> (no default): build it, replace what runs, record it, run the smoke; DEPLOY_ARGS="..." for flags
	@test -n "$(COMMIT)" || { echo "make deploy COMMIT=<sha>: a deploy names what it deploys"; exit 2; }
	@$(PYTHON) scripts/deploy.py up --commit $(COMMIT) $(DEPLOY_ARGS)

deploy-dry: ## What `make deploy COMMIT=<sha>` would do, printed, none of it done
	@test -n "$(COMMIT)" || { echo "make deploy-dry COMMIT=<sha>"; exit 2; }
	@$(PYTHON) scripts/deploy.py up --commit $(COMMIT) --dry-run $(DEPLOY_ARGS)

deploy-rollback: ## Deploy the commit that ran before the current one (the record of scripts/deploy.py)
	@$(PYTHON) scripts/deploy.py rollback $(DEPLOY_ARGS)

deploy-smoke: sync-observatory ## The smoke alone: health of both, /lib/, the pages in headless Chromium, against the stack that runs (DEPLOY_ARGS for its ports)
	@$(PYTHON) scripts/deploy.py smoke $(DEPLOY_ARGS)

.PHONY: test-makefile
test-makefile: ## The Makefile's own plans: `make robots` falls back to build-robot ROBOT=duck when there is no MuJoCo python (dry run, builds nothing)
	@$(PYTHON) scripts/test_makefile_robots.py >$(TEST_TMP)/test_makefile_robots.log 2>&1 \
	  || { cat $(TEST_TMP)/test_makefile_robots.log; echo "test-makefile FAIL"; exit 1; }
	@$(PYTHON) scripts/test_nightly.py >$(TEST_TMP)/test_nightly.log 2>&1 \
	  || { cat $(TEST_TMP)/test_nightly.log; echo "test-makefile FAIL: the nightly run's self-test"; exit 1; }
	@echo "test-makefile PASS"

test-deploy: ## scripts/deploy.py's self-test: a named commit's files, the overlay and its mounts, the record and the rollback, a dry run changing nothing (no Docker)
	@$(PYTHON) scripts/test_deploy.py >$(TEST_TMP)/test_deploy.log 2>&1 \
	  || { cat $(TEST_TMP)/test_deploy.log; echo "test-deploy FAIL"; exit 1; }
	@echo "test-deploy PASS"

sim-deployed: sync-mission-control sync-robots sync-libs sync-observatory ## NOT in CI: the deployed Mission Control (a container) drives the simulated duck from the page (phase 5 item 4c unit C2; resets the simulator, ~10 min); COMMIT=<sha> ROOT=<folder> PROJECT=<not robotics-lab> VIEWER_PORT= MISSION_CONTROL_PORT=
	cd $(MISSION_CONTROL_DIR) && $(SIM_LOCK) -- uv run --frozen python tests/sim_deployed.py --commit $(COMMIT) --root $(ROOT) --project $(PROJECT) --viewer-port $(VIEWER_PORT) --control-port $(MISSION_CONTROL_PORT)

.PHONY: up-viewers down-viewers
up-viewers: up-observatory ## The up-viewers on loopback: the Observatory (:8070), Rerun (:9090) and Lichtblick (:8090) (ADR-0002, ADR-0005)
	@OBSERVATORY_DATA=$(OBSERVATORY_DATA) scripts/up-viewers.sh up

down-viewers: down-observatory ## Stop the up-viewers started by make up-viewers
	@scripts/up-viewers.sh down

ENGINE ?= mujoco
VIDEO_SIZE ?= 1280x720
.PHONY: video
video: sync-observatory ## A run as a video with the robot's model (ADR-0017): make video RUN=<robot/scene/run> [ENGINE=mujoco] [OUT=file.mp4, default the state folder's videos/] [VIDEO_SIZE=1280x720]
	@test -n "$(RUN)" || { echo "video: RUN=<robot/scene/run> is needed"; exit 2; }
	cd $(OBSERVATORY_DIR) && uv run --frozen observatory --data $(OBSERVATORY_DATA) video $(RUN) --engine $(ENGINE) --size $(VIDEO_SIZE) \
	  -o $(abspath $(or $(OUT),$(OBSERVATORY_STATE)/videos/$(subst /,-,$(RUN))-$(ENGINE).mp4))

MUJOCO_PYTHON ?= /work/pollen/microduck_rl/.venv/bin/python
.PHONY: test-contacts
test-contacts: ## The contact check (robots/duck/sim/contacts.py) on a world built in the test: MuJoCo's collision, Pollen's venv (MUJOCO_PYTHON)
	$(MUJOCO_PYTHON) robots/duck/sim/test_contacts.py

.PHONY: test-touches
test-touches: ## The body server's touches patch applied to a copy of Pollen's body_server.py, on a world built here (Pollen's venv); outpost-host setup's revert of an older one
	$(MUJOCO_PYTHON) robots/duck/sim/test_touches.py
	cd libs/simhost && uv run --frozen python tests/test_setup_touches.py

.PHONY: robots rerun-export
# With no MUJOCO_PYTHON (a machine, or a fresh worktree on one, without Pollen's checkout) the target is `build-robot ROBOT=duck`: the pages' "make robots" works anywhere.
ifneq ($(wildcard $(MUJOCO_PYTHON)),)
robots: ## The robots' descriptions (RFC-0011): the duck's URDF and meshes from Pollen's MuJoCo model (MUJOCO_PYTHON); without that python, `build-robot ROBOT=duck`'s
	$(MUJOCO_PYTHON) robots/duck/from_mjcf.py
else
robots:
	@$(MAKE) --no-print-directory build-robot ROBOT=duck
endif


# The duck's meshes for a machine that has no Pollen checkout (CI): microduck_rl at the commit the committed robot.urdf and fk_fixture.json were
# built from (0daab160, develop, 2026-11-10; the commit docs/wip/PHASE0-SPIKE.md records), fetched shallow, and the MuJoCo that built them (3.10.0,
# the version in /work/pollen/microduck_rl/.venv) in a venv of its own, so no lock file changes. A newer commit or MuJoCo shows as a git diff on
SIMULATOR_URL  ?= https://github.com/pollen-robotics/microduck_rl.git
SIMULATOR_SHA  ?= 0daab160d3fb1c2cbaba16a4a19052f36709dd9e
SIMULATOR_DIR  ?= $(HOME)/opt/microduck_rl
SIMULATOR_MJCF ?= $(SIMULATOR_DIR)/src/mjlab_microduck/robot/microduck/robot_allcollisions_backlash.xml
MUJOCO_VERSION ?= 3.10.0
SIMULATOR_VENV ?= $(HOME)/.cache/outpost/simulator-mujoco-venv
.PHONY: show-simulator
show-simulator: ## ENV=pollen: print the pinned microduck_rl commit (`model`) and MuJoCo version (`mujoco`), one per line (CI keys its caches on them)
	@test "$(ENV)" = pollen || { echo "show-simulator: ENV=pollen is the simulator with a pinned checkout"; exit 2; }
	@echo "model $(SIMULATOR_SHA)"
	@echo "mujoco $(MUJOCO_VERSION)"
.PHONY: fetch-simulator
fetch-simulator: ## ENV=pollen: fetch microduck_rl at SIMULATOR_SHA (shallow) into SIMULATOR_DIR, unless the model is there
	@test "$(ENV)" = pollen || { echo "fetch-simulator: ENV=pollen is the simulator with a model to fetch"; exit 2; }
	@if test -f $(SIMULATOR_MJCF); then echo "fetch-simulator: $(SIMULATOR_DIR) is there"; else \
	  mkdir -p $(SIMULATOR_DIR) && cd $(SIMULATOR_DIR) && git init -q . \
	  && git fetch -q --depth 1 $(SIMULATOR_URL) $(SIMULATOR_SHA) && git checkout -q FETCH_HEAD \
	  && test -f $(SIMULATOR_MJCF) && echo "fetch-simulator PASS" || { echo "fetch-simulator FAIL: $(SIMULATOR_SHA) of $(SIMULATOR_URL) did not fetch to $(SIMULATOR_DIR)"; exit 1; }; fi

# `build-robot ROBOT=duck`: the duck's meshes without Pollen's venv: MuJoCo $(MUJOCO_VERSION) in $(SIMULATOR_VENV), the model from `fetch-simulator ENV=pollen`.
# `build-robot ROBOT=<robot>[ <robot>...]` for the LEGO robots (RFC-0011): URDF and meshes by robots/ldraw/from_ldraw.py from the LDraw parts library in $(LDRAW_DIR)
# (ldraw.org complete.zip, unpacked in ~/opt/ldraw): ev3-track3r, ev3-spike3r (LDraw OMR 31313), nxt-shooterbot, ev3-base (MOC-155950).
LDRAW_DIR ?= $(HOME)/opt/ldraw/ldraw
.PHONY: build-robot
build-robot: sync-observatory ## ROBOT=duck: its meshes from Pollen's model (fetch-simulator ENV=pollen, MuJoCo in a venv of its own); ROBOT=lego (all four) or one of ev3-track3r, ev3-spike3r, nxt-shooterbot, ev3-base: the LEGO robots' descriptions from the LDraw library
ifeq ($(ROBOT),duck)
	@$(MAKE) --no-print-directory fetch-simulator ENV=pollen
	@test -x $(SIMULATOR_VENV)/bin/python || uv venv -q $(SIMULATOR_VENV)
	@$(SIMULATOR_VENV)/bin/python -c "import mujoco,sys; sys.exit(mujoco.__version__ != '$(MUJOCO_VERSION)')" 2>/dev/null || uv pip install -q --python $(SIMULATOR_VENV)/bin/python mujoco==$(MUJOCO_VERSION)
	$(SIMULATOR_VENV)/bin/python robots/duck/from_mjcf.py $(SIMULATOR_MJCF)
else
	@test -f $(LDRAW_DIR)/LDConfig.ldr || { echo "build-robot: no LDraw library in $(LDRAW_DIR); unpack ldraw.org's complete.zip into ~/opt/ldraw or set LDRAW_DIR"; exit 2; }
	LDRAW_DIR=$(LDRAW_DIR) $(OBSERVATORY_DIR)/.venv/bin/python robots/ldraw/from_ldraw.py $(if $(filter lego,$(ROBOT)),ev3-track3r ev3-spike3r nxt-shooterbot ev3-base,$(ROBOT))
endif

# The parts library the LEGO meshes are built from, for a machine that has none (CI): ldraw.org's complete.zip, checked against the sha256 of the
# release the committed robot.urdf files were built with (a newer release fails here, loudly, instead of changing the meshes), unpacked so that
# $(LDRAW_DIR) exists. About 140 MB down, 620 MB unpacked, 30 s. Does nothing when the library is already there.
LDRAW_ZIP_URL    ?= https://library.ldraw.org/library/updates/complete.zip
LDRAW_ZIP_SHA256 ?= 023083918da2d3697c794fb4267975509584f3611b993095874206a803fa610f
.PHONY: ldraw-sha
ldraw-sha: ## Print the pinned sha256 of ldraw.org's complete.zip (CI keys its LDraw cache on it)
	@echo $(LDRAW_ZIP_SHA256)
.PHONY: ldraw-fetch
ldraw-fetch: ## Download ldraw.org's complete.zip (sha256 checked) and unpack it as $(LDRAW_DIR), unless it is there; the library folder must be named ldraw
	@if test -f $(LDRAW_DIR)/LDConfig.ldr; then echo "ldraw-fetch: $(LDRAW_DIR) is there"; else \
	  home=$$(dirname $(LDRAW_DIR)); zip=$$(mktemp); mkdir -p $$home \
	  && curl -fsSL --retry 3 -o $$zip $(LDRAW_ZIP_URL) \
	  && echo "$(LDRAW_ZIP_SHA256)  $$zip" | sha256sum -c --quiet - \
	  && unzip -q -o $$zip -d $$home && test -f $(LDRAW_DIR)/LDConfig.ldr \
	  && echo "ldraw-fetch PASS" || { rm -f $$zip; echo "ldraw-fetch FAIL: $(LDRAW_ZIP_URL) did not download, did not match its sha256, or did not unpack to $(LDRAW_DIR)"; exit 1; }; rm -f $$zip; fi

rerun-export: sync-robots ## A run in Rerun with the robot drawn as itself (RFC-0011): make rerun-export RUN=<robot/scene/run> [OUT=file.rrd]
	@test -n "$(RUN)" || { echo "rerun-export: RUN=<robot/scene/run> is needed"; exit 2; }
	@test -d robots/$(firstword $(subst /, ,$(RUN)))/meshes || { echo "no meshes for that robot: make robots"; exit 2; }
	robots/duck/.venv/bin/python $(OBSERVATORY_DIR)/src/observatory/export/rerun_robot.py $(OBSERVATORY_DATA) $(RUN) \
	  robots/$(firstword $(subst /, ,$(RUN)))/robot.urdf $(abspath $(or $(OUT),$(OBSERVATORY_STATE)/rerun/$(subst /,-,$(RUN)).rrd))

# The OBSERVATORY_* names (the MINIVIEW_* names of before the rename are no longer read, ADR-0041).
OBSERVATORY_PORT ?= 8070
OBSERVATORY_DATA ?= /work/robotics-lab/data
OBSERVATORY_STATE ?= /work/robotics-lab/state/miniview
RENDER_PORT ?= 8071
.PHONY: run-render
run-render: sync-observatory ## The render service on 127.0.0.1:$(RENDER_PORT), in the foreground (ADR-0017): reads $(OBSERVATORY_DATA), writes videos to $(OBSERVATORY_STATE)/videos; the Observatory offers Export video when started with OBSERVATORY_RENDER=http://127.0.0.1:$(RENDER_PORT)
	cd $(OBSERVATORY_DIR) && OBSERVATORY_DATA=$(OBSERVATORY_DATA) OBSERVATORY_STATE=$(OBSERVATORY_STATE) exec uv run --frozen observatory render-serve --bind 127.0.0.1:$(RENDER_PORT)

OBSERVATORY_ENV   = OBSERVATORY_PORT=$(OBSERVATORY_PORT) OBSERVATORY_DATA=$(OBSERVATORY_DATA) OBSERVATORY_STATE=$(OBSERVATORY_STATE) OBSERVATORY_UID=$$(id -u) OBSERVATORY_GID=$$(id -g)

.PHONY: up-observatory down-observatory
up-observatory: ## The Observatory's service in Docker on 127.0.0.1:$(OBSERVATORY_PORT), data from $(OBSERVATORY_DATA) (RFC-0009)
	@mkdir -p $(OBSERVATORY_DATA)/runs $(OBSERVATORY_DATA)/scenes $(OBSERVATORY_STATE)
	@$(OBSERVATORY_ENV) docker compose -f $(OBSERVATORY_DIR)/compose.yml up -d --build --wait \
	  && echo "observatory at http://127.0.0.1:$(OBSERVATORY_PORT)/" \
	  || { echo "up-observatory FAIL"; $(OBSERVATORY_ENV) docker compose -f $(OBSERVATORY_DIR)/compose.yml logs --tail 40; exit 1; }

down-observatory: ## Stop the Observatory's service
	@$(OBSERVATORY_ENV) docker compose -f $(OBSERVATORY_DIR)/compose.yml down

.PHONY: run-gate-image
run-gate-image: build-gate-image ## Run the image on this machine with the robot's USB/Bluetooth devices, port on 127.0.0.1 only; recordings go to $(OBSERVATORY_DATA) as Observatory runs
	@mkdir -p $(OBSERVATORY_DATA)/runs $(OBSERVATORY_DATA)/scenes
	docker run --rm -it -p $(GATE_PAGE):8000 -p $(GATE_BIND):8001 -v $(GATE_DATA):/data -v $(OBSERVATORY_DATA):/observatory -e OBSERVATORY_DATA=/observatory -e OUTPOST_DATA_OWNER=$$(id -u):$$(id -g) \
	  $$(test -d /dev/bus/usb && echo --device /dev/bus/usb) \
	  $$(for d in /dev/rfcomm*; do test -e $$d && echo --device $$d; done) \
	  $(GATE_IMAGE) outpost-gate --robot nxt-shooterbot --bind 0.0.0.0:8001 --page 0.0.0.0:8000 --link $(GATE_LINK)

# ---- Hardware (manual, needs the robot; never in CI) -------------------------

.PHONY: test-hardware
test-hardware: sync-gate ## Checks on the real NXT: sensors, link speed, the robotd deadman, stop-on-SIGTERM, stop-on-connect (MOVES the tracks briefly: lift the robot; stop the gate first)
	@read -r -p "Robot lifted and the gate stopped? [y/N] " ok; test "$$ok" = y || { echo "test-hardware SKIPPED"; exit 1; }
	$(GATE_APP_DIR)/scripts/nxc.sh $(GATE_APP_DIR)/programs/robotd.nxc
	$(GATE_PY) $(GATE_DIR)/tests/hw_read_sensors.py
	@test -e /dev/rfcomm0 && $(GATE_PY) $(GATE_DIR)/tests/hw_link_speed.py || echo "SKIP hw_link_speed.py: no /dev/rfcomm0"
	$(GATE_PY) $(GATE_DIR)/tests/hw_deadman.py
	$(GATE_PY) $(GATE_DIR)/tests/hw_stop_on_sigterm.py
	$(GATE_PY) $(GATE_DIR)/tests/hw_stop_on_connect.py
	@echo "test-hardware PASS"

# ---- Docs --------------------------------------------------------------------

$(VENV_DIR):
	$(PYTHON) -m venv $(VENV_DIR)
	$(PIP) install --quiet --upgrade pip

.PHONY: docs-install
docs-install: $(VENV_DIR) ## Install/refresh docs dependencies into .venv
	$(PIP) install --quiet -r $(DOCS_REQS)
	@echo "docs deps installed in $(VENV_DIR)"

.PHONY: docs-serve
docs-serve: docs-install ## Run local docs site at http://$(DOCS_BIND):$(DOCS_PORT)
	$(MKDOCS) serve --dev-addr $(DOCS_BIND):$(DOCS_PORT)

.PHONY: docs-build
docs-build: docs-install ## Build static site into ./site (strict — fails on broken refs)
	$(MKDOCS) build --strict --clean
	@echo "docs built → ./site"

# markdownlint-cli, pinned like flotilla; a local install of the same version is used when present.
MARKDOWNLINT ?= $(shell markdownlint --version 2>/dev/null | grep -qx 0.50.0 && echo markdownlint || echo npx --yes markdownlint-cli@0.50.0)

.PHONY: docs-lint
docs-lint: ## Lint every Markdown file (.markdownlint.json)
	@env -u NODE_OPTIONS $(MARKDOWNLINT) . && echo "docs-lint PASS" || { echo "docs-lint FAIL (make docs-lint-fix fixes most)"; exit 1; }

.PHONY: install-hooks
install-hooks: ## Install scripts/pre-commit as this checkout's git pre-commit hook (Markdown lint and the names guard on what is staged)
	@hook=$$(git rev-parse --git-path hooks/pre-commit) && mkdir -p $$(dirname $$hook) && install -m 755 scripts/pre-commit $$hook && echo "install-hooks PASS: $$hook"

.PHONY: docs-lint-fix
docs-lint-fix: ## Apply markdownlint's own fixes; long lines are left to fix by hand
	@env -u NODE_OPTIONS $(MARKDOWNLINT) --fix . || true
	@$(MAKE) --no-print-directory docs-lint

.PHONY: docs-validate
docs-validate: docs-lint docs-build ## Markdown lint plus the strict build
	@echo "docs validate OK"

SCREENSHOT_SHOTS ?= observatory-runs-dark-1440,observatory-3d-dark-1440,control-robot-dark-1440

.PHONY: screenshots
screenshots: sync-observatory ## Retake the README's and docs' screenshots (docs/assets/screenshots) from a fixture run and the fake robot in headless Chromium; no simulator, no robot; the duck's body needs its meshes (make robots)
	@cd $(OBSERVATORY_DIR) && uv run --frozen python ../../scripts/look_shots.py --out ../../docs/assets/screenshots --only $(SCREENSHOT_SHOTS)
	@rm -f docs/assets/screenshots/shots.json && ls -l docs/assets/screenshots && echo "screenshots PASS"

.PHONY: screenshots-gate
screenshots-gate: sync-observatory sync-gate ## Retake the NXT web guide's screenshots (docs/assets/screenshots/guides/nxt-web) against nxt-web --fake on port 18210 in headless Chromium; no robot, no USB, no Bluetooth
	@cd $(OBSERVATORY_DIR) && uv run --frozen python ../../scripts/nxt_shots.py --out ../../docs/assets/screenshots/guides/nxt-web
	@echo "screenshots-gate PASS"

GUIDE_APPS ?= mission-control,observatory
GUIDE_ONLY ?=

.PHONY: screenshots-guides
screenshots-guides: sync-observatory ## Retake the user guides' walkthrough shots (docs/assets/screenshots/guides/<app>/, dark, 1440 wide) from a fixture run and the fake robot; GUIDE_APPS=mission-control|observatory, GUIDE_ONLY=<app>-<step>,...; the body steps need the duck's meshes (make robots)
	@cd $(OBSERVATORY_DIR) && uv run --frozen python ../../scripts/look_shots.py --out ../../docs/assets/screenshots --guides $(GUIDE_APPS) $(if $(GUIDE_ONLY),--only $(GUIDE_ONLY))
	@ls -l docs/assets/screenshots/guides/* && echo "screenshots-guides PASS"

.PHONY: docs-clean
docs-clean: ## Remove built site
	rm -rf site/
	@echo "site/ removed"

.PHONY: clean
clean: docs-clean ## Remove all build artifacts (keeps venvs, recordings and config)
	rm -rf $(GATE_APP_DIR)/build
	find . -name __pycache__ -type d -prune -not -path "./.venv/*" -not -path "./$(GATE_DIR)/.venv/*" -exec rm -rf {} +
	@echo "clean PASS"
