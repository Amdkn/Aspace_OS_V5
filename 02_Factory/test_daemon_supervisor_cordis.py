"""D-N055 H-M5 (V5-DN055-RECON-01) — enregistrement effectif de la fiber
Fondation 13→1 au superviseur Cordis.

La réconciliation H-M5 a établi BLOCKED_RUNTIME : la fiber était
manifestée (fondation-13-1.manifest.json) mais absente du registre du
superviseur, donc aucun enregistrement n'était prouvé au pin effectif.
Ces tests verrouillent le correctif : présence au registre, adresse
égale à l'id du manifeste, borrow en déclaration d'état (aucun spawn,
périmètre R5), conflit de propriété refusé, dispose propre, et portée
de spawn inchangée. Ils ne prouvent ni bail réel ni disponibilité —
l'admission du canari intégré reste gatée sur ces preuves-là.
"""

import json
import sys
import unittest
from pathlib import Path

FACTORY_DIR = Path(__file__).resolve().parent
REPO_ROOT = FACTORY_DIR.parent
sys.path.insert(0, str(FACTORY_DIR / "01_Kernel_Gates"))

from daemon_supervisor_cordis import (  # noqa: E402
    SPAWNABLE_FIBER,
    CordisAutomatonDaemonSupervisor,
    prove_fondation_registration,
)

FIBER_ID = "fiber:a0:fondation-13-1"
MANIFEST_PATH = (
    REPO_ROOT
    / "01_Forkable"
    / "FKB00_Runtime"
    / "00_A0_Core"
    / "fondation-13-1.manifest.json"
)


class FondationRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.sup = CordisAutomatonDaemonSupervisor(v5_root=REPO_ROOT)

    def test_registry_contains_fondation_at_manifest_address(self):
        manifest_id = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["id"]
        self.assertEqual(manifest_id, FIBER_ID)
        self.assertIn(FIBER_ID, self.sup.fibers)
        fiber = self.sup.fibers[FIBER_ID]
        self.assertEqual(
            fiber.submodule_path,
            "01_Forkable/FKB00_Runtime/00_A0_Core/fondation-13-1",
        )
        self.assertEqual(fiber.language_runtime, "rust")
        self.assertEqual(fiber.state, "DORMANT_FIBER")

    def test_borrow_is_state_only_and_spawns_nothing(self):
        result = self.sup.borrow_fiber_rust_style(FIBER_ID, "A0-AMADEUS", ttl_sec=300)
        self.assertTrue(result["borrowed"])
        self.assertNotIn("spawned", result)
        self.assertNotIn(FIBER_ID, self.sup._spawned)
        fiber = self.sup.fibers[FIBER_ID]
        self.assertEqual(fiber.state, "LEASED_ACTIVE")
        self.assertEqual(fiber.active_holon_borrower, "A0-AMADEUS")

    def test_second_borrower_is_refused(self):
        self.sup.borrow_fiber_rust_style(FIBER_ID, "A0-AMADEUS", ttl_sec=300)
        refused = self.sup.borrow_fiber_rust_style(FIBER_ID, "A0-OTHER", ttl_sec=300)
        self.assertFalse(refused["borrowed"])
        self.assertIn("OWNERSHIP_CONFLICT", refused["reason"])

    def test_dispose_returns_dormant_with_recorded_cleanups(self):
        self.sup.borrow_fiber_rust_style(FIBER_ID, "A0-AMADEUS", ttl_sec=300)
        disposed = self.sup.release_and_dispose_fiber(FIBER_ID)
        self.assertEqual(disposed["new_state"], "DORMANT_FIBER")
        self.assertEqual(disposed["revertible_cleanups_executed"], ["release_lease_record"])
        self.assertFalse(disposed["spawned_process"]["stopped"])
        self.assertIsNone(self.sup.fibers[FIBER_ID].active_holon_borrower)

    def test_registration_does_not_widen_spawn_scope(self):
        self.assertEqual(SPAWNABLE_FIBER, "fiber:a0:agent-zero-cortex")

    def test_status_report_counts_fondation(self):
        report = self.sup.status_report()
        self.assertIn(FIBER_ID, report["dormant_fibers"])
        self.sup.borrow_fiber_rust_style(FIBER_ID, "A0-AMADEUS", ttl_sec=300)
        report = self.sup.status_report()
        self.assertIn(FIBER_ID, report["active_fibers"])

    def test_proof_function_passes(self):
        proof = prove_fondation_registration(self.sup)
        self.assertTrue(proof["registered"])
        self.assertEqual(proof["manifest_id"], FIBER_ID)
        self.assertTrue(proof["borrowed"])
        self.assertFalse(proof["spawned"])
        self.assertTrue(proof["ownership_conflict_refused"])
        self.assertEqual(proof["disposed_state"], "DORMANT_FIBER")
        self.assertTrue(proof["spawn_scope_unchanged"])


if __name__ == "__main__":
    unittest.main()
