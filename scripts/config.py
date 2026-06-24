"""
ETSI / 3GPP TR 36.885 scenario parameters and sampling configuration.
Simulation step: 100 ms (per 3GPP TR 36.885 evaluation setup).
Car-following: ACC model.  Equilibrium spacing = ACC_MIN_GAP + headway_s * v
headway_s is back-calculated so equilibrium spacing matches ETSI density.
"""

# ---------------------------------------------------------------------------
# Road
# ---------------------------------------------------------------------------
ROAD_LENGTH_M  = 2000         # sampling / evaluation window (m)
WRAP_BUFFER_M  = 200          # extra edge length beyond sampling window for TraCI wrap-around
N_LANES        = 3            # lanes per direction (3GPP TR 36.885: 3 lanes)

# ACC model minimum gap (metres); used in headway_s calculation
ACC_MIN_GAP   = 2.0

# ---------------------------------------------------------------------------
# ETSI scenarios
# headway_s = (spacing_per_lane - ACC_MIN_GAP) / speed_ms
#           = (1000 / (density / N_LANES) - ACC_MIN_GAP) / (speed_kmh / 3.6)
# ---------------------------------------------------------------------------
# headway_s = (spacing_per_lane - ACC_MIN_GAP) / speed_ms
# where spacing_per_lane = ROAD_LENGTH_M / (n_per_dir / N_LANES)
#       n_per_dir        = density_veh_km * ROAD_LENGTH_M/1000 / 2   (half total goes each way)
# etsi1-4 all give ~2.44 s (near-capacity flow with realistic time-headway)
SCENARIOS = {
    "etsi1": {"speed_kmh": 250, "density_veh_km":  35, "headway_s": 2.444},
    "etsi2": {"speed_kmh": 140, "density_veh_km":  62, "headway_s": 2.441},
    "etsi3": {"speed_kmh":  70, "density_veh_km": 123, "headway_s": 2.411},
    "etsi4": {"speed_kmh":  50, "density_veh_km": 167, "headway_s": 2.440},
    "etsi5": {"speed_kmh":  50, "density_veh_km": 333, "headway_s": 1.151},
    "etsi6": {"speed_kmh":  50, "density_veh_km": 500, "headway_s": 0.719},
}

# ---------------------------------------------------------------------------
# Simulation timing
# ---------------------------------------------------------------------------
SIM_STEP_S      = 0.1         # 100 ms per step
WARMUP_S        = 60.0        # discard first 60 s

# Simulation duration per scenario (after warm-up).
# Worst case: ETSI #1 (35 veh/km) needs ~10 000 frames for 10 K samples
# with ~1 usable window per frame.  1200 s >> 10 000 × 0.1 s = 1000 s.
SIM_DURATION_S  = 1200.0

# ---------------------------------------------------------------------------
# Sampling  {K: (n_tx_agents, n_v2i, n_samples)}
# Total vehicles per window = 2*K + 4  (K Tx + K Rx + 4 V2I)
# ---------------------------------------------------------------------------
N_V2I = 4

K_CONFIGS = {
    4:  {"n_samples": 5_000,  "total_vehicles": 2 * 4  + N_V2I},  # 12
    8:  {"n_samples": 10_000, "total_vehicles": 2 * 8  + N_V2I},  # 20
    16: {"n_samples": 10_000, "total_vehicles": 2 * 16 + N_V2I},  # 36
}

# ---------------------------------------------------------------------------
# Derived helpers
# ---------------------------------------------------------------------------
def n_vehicles(scenario: str) -> int:
    """Total vehicles to place on the circular road for a given scenario."""
    density = SCENARIOS[scenario]["density_veh_km"]
    return round(density * ROAD_LENGTH_M / 1000)


def min_window_length_m(k: int) -> float:
    """Expected spatial window length needed to capture total_vehicles."""
    total = K_CONFIGS[k]["total_vehicles"]
    # iterate over all scenarios and return max required length
    lengths = []
    for sc in SCENARIOS.values():
        avg_spacing = 1000 / sc["density_veh_km"]  # metres between vehicles
        lengths.append(total * avg_spacing)
    return max(lengths)


if __name__ == "__main__":
    print("=== Scenario summary ===")
    for name, sc in SCENARIOS.items():
        n = n_vehicles(name)
        print(f"  {name}: {sc['speed_kmh']:>3} km/h, "
              f"{sc['density_veh_km']:>3} veh/km, "
              f"{n:>4} vehicles on {ROAD_LENGTH_M}m road")

    print("\n=== Sampling summary ===")
    for k, cfg in K_CONFIGS.items():
        print(f"  K={k:>2}: {cfg['total_vehicles']:>2} veh/window, "
              f"{cfg['n_samples']:>6} samples, "
              f"max window ≈ {min_window_length_m(k):.0f} m")

    print("\n=== Simulation timing ===")
    total_steps = int(SIM_DURATION_S / SIM_STEP_S)
    print(f"  Step: {int(SIM_STEP_S*1000)} ms")
    print(f"  Warm-up: {WARMUP_S:.0f} s")
    print(f"  Duration after warm-up: {SIM_DURATION_S:.0f} s  ({total_steps} steps)")
