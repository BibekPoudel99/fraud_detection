"use strict";

(() => {
  if (new URLSearchParams(window.location.search).get("mock") !== "1") return;

  const tiers = [
    { risk_tier: "APPROVE", fraud_probability: 0.24 },
    { risk_tier: "REVIEW", fraud_probability: 0.70 },
    { risk_tier: "HIGH_RISK", fraud_probability: 0.93 }
  ];
  let nextId = 1;
  let timer;

  function publishMockPrediction() {
    const tier = tiers[(nextId - 1) % tiers.length];
    const prediction = {
      type: "prediction",
      id: nextId,
      transaction_id: `mock:${String(nextId).padStart(6, "0")}`,
      risk_tier: tier.risk_tier,
      fraud_probability: tier.fraud_probability,
      model_version: "mock-model",
      source: "mock",
      decision_written_at: new Date().toISOString()
    };
    nextId += 1;
    window.dispatchEvent(
      new CustomEvent("fraud-monitor:prediction", { detail: prediction })
    );
  }

  timer = window.setInterval(publishMockPrediction, 1800);
  window.addEventListener("pagehide", () => window.clearInterval(timer), {
    once: true
  });
  publishMockPrediction();
})();
