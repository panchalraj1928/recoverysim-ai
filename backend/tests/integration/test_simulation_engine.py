from app.simulation.engine import SimulationEngine


def test_simulation_engine_execution():
    result = SimulationEngine.run_simulation(
        simulation_id="sim_integration_01",
        scenario_type="service_unavailable",
        project_environment="staging",
        parameters={"target_service": "payment-api"},
    )

    assert result["status"] == "completed"
    assert "telemetry" in result
    assert result["analysis"]["match"] is True
    assert len(result["analysis"]["recommendations"]) > 0
    assert result["report"]["scenario_type"] == "service_unavailable"
