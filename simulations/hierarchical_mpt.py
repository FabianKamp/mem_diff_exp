# %%
"""
Hierarchical Multinomial Processing Tree (MPT) for memory differentiation.

Decision tree:
- CID=S:  p = 0.5(1-m_S) + m_S           [semantic trace only]
- CID=V:  p = 0.5(1-m_V) + m_V           [visual trace only]
- CID=SV: p = 0.5(1-m_S)(1-m_V) + m_S(1-m_V) + b·m_S·m_V  [both traces]

Memory traces m_jk use probit link with non-centered session effects.

Key outputs:
- m: memory traces, shape (session, 4) where columns are [S_short, V_short, S_long, V_long]
- b: SV bias per session
- interaction: (m_S_long - m_S_short) - (m_V_long - m_V_short)
"""

# %%
from pathlib import Path
import os
import numpy as np
import pandas as pd
import pymc as pm
import pytensor.tensor as pt
from scipy.special import ndtr as Phi  # standard normal CDF
import arviz as az
import matplotlib.pyplot as plt
import seaborn as sns
import json

# %%
# colors 
color_dict = {
    "semantic": "#E69F00", 
    "visual": "#0072B2", 
    "mixed": "#009E73", 
    "difference": "#000000",
}

colors_palette = list(color_dict.values())
sns.set_palette(colors_palette)
sns.set_theme(style="ticks")

#  set directories
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(os.path.dirname(script_dir))

RUN_SIMULATION = False
RESAMPLE_OBSERVED = False  # Set True to resample, False to load from disk

# %%
def load_data() -> pd.DataFrame:
    """Load and preprocess memory differentiation experiment data.

    Loads visual-vs-semantic and mixed condition data, excludes bad sessions,
    and returns a combined DataFrame ready for MPT modeling.

    Returns
    -------
    pd.DataFrame
        Columns:
        - session: unique participant identifier
        - condition: condition type ('V' = visual, 'S' = semantic, 'SV' = mixed)
        - encoding: encoding time ('short' = 0.4s, 'long' = 2.0s)
        - y: number of successes (hits for V/S, semantic choices for SV)
        - n: number of trials
    """
    # load data - visual vs. semantic
    vs_data = pd.read_csv("./output_data/aggregated/aggregated_v1_vs.csv")
    mixed_data = pd.read_csv("./output_data/aggregated/aggregated_v1_mixed.csv")

    # exclude bad sessions
    with open("./output_data/excluded_sessions/exclude_sessions_v1.json", "r") as file:
        excluded = json.load(file)["to_exclude"]

    vs_data = vs_data.loc[~vs_data.session_id.isin(excluded)]
    mixed_data = mixed_data.loc[~mixed_data.session_id.isin(excluded)]

    # concat data files
    vs_data["y"] = vs_data["hits"]
    vs_data["n"] = vs_data["valid_responses"]
    
    mixed_data["y"] = mixed_data["count_semantic"]
    mixed_data["n"] = mixed_data["count_semantic"] + mixed_data["count_visual"]

    rel_cols = ["session_id", "time", "condition_name", "y", "n"]
    complete_data = pd.concat([vs_data[rel_cols], mixed_data[rel_cols]])

    complete_data.rename(columns=dict(
        session_id="session",
        condition_name="condition", 
        time="encoding"
    ), inplace=True)

    complete_data = complete_data.assign(
        condition = complete_data.condition.map({"visual": "V", "semantic": "S", "mixed": "SV"}),
        encoding = complete_data.encoding.map({0.4: "short", 2.0: "long"}),
    )
    
    print("Total n = ", complete_data.session.nunique())
    return complete_data


# %%
def simulate_data(
    n_sessions: int,
    alpha: np.ndarray,
    beta: float,
    seed: int | None = None,
) -> tuple[pd.DataFrame, dict]:
    """
    Simulate data from the MPT model.

    Parameters
    ----------
    n_sessions : int
        Number of sessions (subjects).
    alpha : array of shape (4,)
        True group-level memory parameters (probit scale):
        [S_short, V_short, S_long, V_long].
    beta : float
        True group-level bias (probit scale).
    seed : int, optional
        Random seed for reproducibility.

    Returns
    -------
    df : pd.DataFrame
        DataFrame with columns: session, condition, encoding, y, n.
    true_params : dict
        Dictionary with m_mu, b_mu, interaction (all on probability scale).
    """
    if seed is not None:
        np.random.seed(seed)

    n_per_cell = 26  # fixed

    # Design: each session has all (condition × encoding) combinations
    cid_labels = ["S", "V", "SV"]
    ret_labels = ["short", "long"]

    rows = []
    for sess in range(n_sessions):
        for cid_val in cid_labels:
            for ret in ret_labels:
                rows.append({
                    "session": f"S{sess:02d}",
                    "condition": cid_val,
                    "encoding": ret,
                    "n": n_per_cell,
                })

    df = pd.DataFrame(rows)

    # Encode for simulation
    cid_map = {"S": 0, "V": 1, "SV": 2}
    cid = df["condition"].map(cid_map).values

    # TID and memory indices (same as build_mpt_model)
    tid_map = {"short": 1, "long": 2}
    tid = df["encoding"].map(tid_map).values
    ks = 2 * tid - 2  # 0 or 2
    kv = 2 * tid - 1  # 1 or 3

    # Transform to probability scale
    m_mu = Phi(alpha)  # group-level memory
    b_mu = Phi(beta)   # group-level bias

    # Look up memory traces
    m_S = m_mu[ks]
    m_V = m_mu[kv]

    p_true = np.where(
        cid == 0,
        0.5 + 0.5 * m_S,
        np.where(
            cid == 1,
            0.5 + 0.5 * m_V,
            0.5 * (1 - m_S) * (1 - m_V) + m_S * (1 - m_V) + b_mu * m_S * m_V,
        ),
    )
    df["y"] = np.random.binomial(df["n"].values, p_true)

    # Interaction on probability scale
    interaction = (m_mu[2] - m_mu[0]) - (m_mu[3] - m_mu[1])

    true_params = {
        "m_mu": m_mu,      # group-level memory (probability scale)
        "b_mu": b_mu,      # group-level bias (probability scale)
        "interaction": interaction,
    }

    return df, true_params


# %%
def build_mpt(df: pd.DataFrame) -> pm.Model:
    """
    Build the hierarchical MPT model from a DataFrame.

    Parameters
    ----------
    df : pd.DataFrame
        DataFrame with columns:
        - session: session identifier
        - condition: "S", "V", or "SV"
        - encoding: "short" or "long"
        - y: observed hit counts
        - n: number of trials

    Returns
    -------
    pm.Model
        Compiled PyMC model.

    Notes
    -----
    Memory parameter indices:
        k=0: S_short  (semantic, short encoding)
        k=1: V_short  (visual, short encoding)
        k=2: S_long   (semantic, long encoding)
        k=3: V_long   (visual, long encoding)

    Key deterministics:
        - m: memory traces on probability scale, shape (session, 4)
        - b: SV bias on probability scale, shape (session,)
        - b_mu: Φ(β) — median participant's bias
        - b_mean: Φ(β/√(1+σ_b²)) — population mean of bias
        - interaction: (m_S_long - m_S_short) - (m_V_long - m_V_short)
    """
    # Encode categorical variables
    session_labels = df["session"].unique()
    session_map = {s: i for i, s in enumerate(session_labels)}
    sid = df["session"].map(session_map).values

    cid_map = {"S": 0, "V": 1, "SV": 2}
    cid = df["condition"].map(cid_map).values

    # TID: encoding type (1=short, 2=long, as in model spec)
    tid_map = {"short": 1, "long": 2}
    tid = df["encoding"].map(tid_map).values

    # Memory parameter indices (0-indexed version of model formula)
    # Model: KS = 2·TID - 1, KV = 2·TID  (1-indexed, gives 1,2,3,4)
    # Code:  ks = 2·TID - 2, kv = 2·TID - 1  (0-indexed, gives 0,1,2,3)
    ks = 2 * tid - 2  # 0 (short·S) or 2 (long·S)
    kv = 2 * tid - 1  # 1 (short·V) or 3 (long·V)

    y = df["y"].values
    n = df["n"].values

    n_sessions = len(session_labels)
    n_obs = len(df)

    coords = {
        "session": session_labels,
        "memory": ["S_short", "V_short", "S_long", "V_long"],
        "obs": np.arange(n_obs),
    }

    with pm.Model(coords=coords) as model:
        # Group-level means (probit scale)
        alpha = pm.Normal("alpha", mu=0, sigma=1, dims="memory")
        # Informative prior on bias: centered on 0.5 (probit=0), tighter variance
        # sigma=0.5 → 95% prior mass in [Φ(-1), Φ(1)] = [0.16, 0.84]
        beta = pm.Normal("beta", mu=0, sigma=0.5)

        # Session SD for bias (separate from memory parameters)
        sigma_bias = pm.Exponential("sigma_bias", lam=2)

        # LKJ Cholesky factor for covariance among memory parameters
        # sd_dist defines prior on session SDs; L is Cholesky of full covariance
        L, R, sigma = pm.LKJCholeskyCov(
            "cov_chol",
            n=4,
            eta=2,
            sd_dist=pm.Exponential.dist(lam=2),
            compute_corr=True,
            store_in_trace=False
        )

        pm.Deterministic("R", R)  # correlation matrix (4×4)
        pm.Deterministic("sigma", sigma, dims="memory")  # session SDs

        # Standardised offsets (non-centered parameterisation)
        z_memory = pm.Normal("z_memory", mu=0, sigma=1, dims=("session", "memory"))
        z_bias = pm.Normal("z_bias", mu=0, sigma=1, dims="session")

        # Session deviations: gamma_j = L @ z_j  (L already has scale built in)
        gamma = pm.Deterministic(
            "gamma",
            pt.dot(z_memory, L.T),
            dims=("session", "memory"),
        )

        # Memory traces: m_jk = Phi(alpha_k + gamma_jk)
        m = pm.Deterministic(
            "m",
            pm.math.invprobit(alpha + gamma),
            dims=("session", "memory"),
        )

        # SV bias: b_j = Phi(beta + sigma_bias * z_bias_j)
        b = pm.Deterministic(
            "b",
            pm.math.invprobit(beta + sigma_bias * z_bias),
            dims="session",
        )

        # Group-level parameters on probability scale (for interpretation)
        m_mu = pm.Deterministic(
            "m_mu",
            pm.math.invprobit(alpha),
            dims="memory",
        )
        b_mu = pm.Deterministic(
            "b_mu",
            pm.math.invprobit(beta),
        )
        # Population mean of b: E[Φ(β + σ_b·z)] = Φ(β / √(1 + σ_b²))
        b_mean = pm.Deterministic(
            "b_mean",
            pm.math.invprobit(beta / pt.sqrt(1 + sigma_bias**2)),
        )

        # Interaction on probability scale: (m_S_long - m_S_short) - (m_V_long - m_V_short)
        interaction = pm.Deterministic(
            "interaction",
            (m_mu[2] - m_mu[0]) - (m_mu[3] - m_mu[1]),
        )

        # Look up memory traces: m^S_i = m[SID[i], KS[i]], m^V_i = m[SID[i], KV[i]]
        m_S = m[sid, ks]
        m_V = m[sid, kv]
        b_obs = b[sid]

        # Compute p based on condition (CID: 0=S, 1=V, 2=SV)
        p_S = 0.5 + 0.5 * m_S
        p_V = 0.5 + 0.5 * m_V
        p_SV = (
            0.5 * (1 - m_S) * (1 - m_V)
            + m_S * (1 - m_V)
            + b_obs * m_S * m_V
        )

        p = pm.Deterministic(
            "p",
            pt.switch(
                pt.eq(cid, 0), p_S,             # if cid==0, then p_S
                pt.switch(                      # else
                    pt.eq(cid, 1), p_V,         # if cid==1, then p_V
                    p_SV                        # else p_SV
                ),
            ),
            dims="obs",
        )

        pm.Binomial("y_obs", n=n, p=p, observed=y, dims="obs")

    return model

# %%
def plot_diagnostics(
    trace: az.InferenceData,
    df: pd.DataFrame,
    fig_dir: Path,
    true_params: dict | None = None,
) -> None:
    """
    Generate diagnostic plots for the MPT model.

    Parameters
    ----------
    trace : az.InferenceData
        Posterior samples from pm.sample().
    df : pd.DataFrame
        Data used for fitting (for response barplot).
    fig_dir : Path
        Directory to save figures.
    true_params : dict, optional
        If provided (simulation), adds true values to plots.
        Keys: m_mu, b_mu, interaction.
    """
    fig_dir = Path(fig_dir)
    fig_dir.mkdir(parents=True, exist_ok=True)

    # 1. Trace plot for diagnostics (chain mixing)
    az.plot_trace(trace, var_names=["m_mu", "b_mu", "interaction"])
    plt.tight_layout()
    plt.savefig(fig_dir / "trace_diagnostics.png", dpi=150)
    plt.close()

    # 2. Posterior of interaction effect (key hypothesis test)
    fig, ax = plt.subplots(figsize=(6, 4))
    az.plot_posterior(
        trace,
        var_names=["interaction"],
        ref_val=0,
        rope=[-0.05, 0.05],
        ax=ax,
    )
    if true_params is not None:
        ax.axvline(
            true_params["interaction"],
            color="red",
            linestyle="--",
            label=f"True = {true_params['interaction']:.2f}",
        )
        ax.legend()
    ax.set_title("Interaction (prob scale): (m_S_long - m_S_short) - (m_V_long - m_V_short)")
    plt.tight_layout()
    plt.savefig(fig_dir / "interaction_posterior.png", dpi=150)
    plt.close()

    # 3. Forest plot of group-level parameters (probability scale)
    fig, ax = plt.subplots(figsize=(8, 5))
    az.plot_forest(trace, var_names=["m_mu", "b_mu"], combined=True, ax=ax)
    if true_params is not None:
        for val in true_params["m_mu"]:
            ax.axvline(val, color="red", linestyle="--", alpha=0.5)
        ax.axvline(true_params["b_mu"], color="red", linestyle="--", alpha=0.5)
        ax.set_title("Group-level parameters (prob scale) — red dashed = true values")
    else:
        ax.set_title("Group-level parameters (prob scale)")
    ax.set_xlim(0, 1)
    plt.tight_layout()
    plt.savefig(fig_dir / "parameters_forest.png", dpi=150)
    plt.close()

    # 4. Correlation matrix heatmap
    fig, ax = plt.subplots(figsize=(5, 5))
    R_mean = trace.posterior["R"].mean(dim=["chain", "draw"]).values
    im = ax.imshow(R_mean, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(4))
    ax.set_yticks(range(4))
    labels = ["S_short", "V_short", "S_long", "V_long"]
    ax.set_xticklabels(labels, rotation=45, ha="right")
    ax.set_yticklabels(labels)
    ax.set_title("Session-level correlation (R)")
    plt.colorbar(im, ax=ax)
    plt.tight_layout()
    plt.savefig(fig_dir / "correlation_matrix.png", dpi=150)
    plt.close()

    # 5. Barplot of observed responses by condition
    fig, ax = plt.subplots(figsize=(8, 5))
    summary = df.groupby(["condition", "encoding"]).agg(
        hits=("y", "sum"),
        trials=("n", "sum"),
    ).reset_index()
    summary["proportion"] = summary["hits"] / summary["trials"]

    conditions = ["S", "V", "SV"]
    encodings = ["short", "long"]
    x = np.arange(len(conditions))
    width = 0.35

    for i, enc in enumerate(encodings):
        enc_data = summary[summary["encoding"] == enc]
        enc_data = enc_data.set_index("condition").loc[conditions]
        offset = (i - 0.5) * width
        ax.bar(x + offset, enc_data["proportion"], width, label=enc)

    ax.set_xlabel("Condition")
    ax.set_ylabel("Proportion correct")
    ax.set_title("Observed responses by condition and encoding")
    ax.set_xticks(x)
    ax.set_xticklabels(conditions)
    ax.set_ylim(0, 1)
    ax.axhline(0.5, color="gray", linestyle="--", alpha=0.5, label="chance")
    ax.legend()
    plt.tight_layout()
    plt.savefig(fig_dir / "responses_barplot.png", dpi=150)
    plt.close()

    # 6. Pair plot: alpha (memory) vs beta (bias) — shows the m-b tradeoff
    az.plot_pair(
        trace,
        var_names=["alpha", "beta"],
        kind="kde",
        marginals=True,
        figsize=(10, 10),
    )
    plt.suptitle("α (memory, probit) vs β (bias, probit) — posterior correlations", y=1.02)
    plt.tight_layout()
    plt.savefig(fig_dir / "alpha_beta_pairplot.png", dpi=150)
    plt.close()

    print(f"\nPlots saved to {fig_dir}:")
    print("  - trace_diagnostics.png")
    print("  - interaction_posterior.png")
    print("  - parameters_forest.png")
    print("  - correlation_matrix.png")
    print("  - responses_barplot.png")
    print("  - alpha_beta_pairplot.png")


def plot_ppc(
    ppc: az.InferenceData,
    df: pd.DataFrame,
    fig_dir: Path,
) -> pd.DataFrame:
    """
    Compute and plot posterior predictive check.

    Parameters
    ----------
    ppc : az.InferenceData
        Posterior predictive samples from pm.sample_posterior_predictive().
    df : pd.DataFrame
        Observed data with columns: condition, encoding, y, n.
    fig_dir : Path
        Directory to save the PPC plot.

    Returns
    -------
    pd.DataFrame
        Summary table with observed vs predicted by condition × encoding.
    """
    fig_dir = Path(fig_dir)
    fig_dir.mkdir(parents=True, exist_ok=True)

    print("\nPosterior Predictive Check")

    # Get observed and predicted
    y_obs = df["y"].values
    n_trials = df["n"].values
    y_pred = ppc.posterior_predictive["y_obs"].values  # shape: (chain, draw, obs)

    # Compute proportions
    p_obs = y_obs / n_trials
    p_pred = y_pred / n_trials  # shape: (chain, draw, obs)

    # Flatten chains and draws
    p_pred_flat = p_pred.reshape(-1, p_pred.shape[-1])  # (samples, obs)

    # Create a copy to avoid modifying the original
    df_ppc = df.copy()
    df_ppc["p_obs"] = p_obs
    df_ppc["p_pred_mean"] = p_pred_flat.mean(axis=0)
    df_ppc["p_pred_lo"] = np.percentile(p_pred_flat, 5, axis=0)   # 90% HDI
    df_ppc["p_pred_hi"] = np.percentile(p_pred_flat, 95, axis=0)  # 90% HDI

    # Aggregate by condition and encoding
    ppc_summary = df_ppc.groupby(["condition", "encoding"]).agg(
        obs_mean=("p_obs", "mean"),
        pred_mean=("p_pred_mean", "mean"),
        pred_lo=("p_pred_lo", "mean"),
        pred_hi=("p_pred_hi", "mean"),
    ).reset_index()

    print(ppc_summary)

    # PPC plot
    fig, ax = plt.subplots(figsize=(7, 5))

    conditions = ["S", "V", "SV"]
    encodings = ["short", "long"]
    enc_colors = {"short": "#56B4E9", "long": "#D55E00"}  # Okabe-Ito blue/vermillion
    x = np.arange(len(conditions))
    width = 0.3

    for i, enc in enumerate(encodings):
        enc_data = ppc_summary[ppc_summary["encoding"] == enc].set_index("condition").loc[conditions]
        offset = (i - 0.5) * width
        color = enc_colors[enc]

        # Predicted with 90% HDI
        ax.errorbar(
            x + offset, enc_data["pred_mean"],
            yerr=[enc_data["pred_mean"] - enc_data["pred_lo"],
                  enc_data["pred_hi"] - enc_data["pred_mean"]],
            fmt="s", capsize=5, capthick=1.5, markersize=10, zorder=2,
            color=color, ecolor=color, label=f"{enc} predicted",
            markerfacecolor=color, markeredgecolor="white", markeredgewidth=1,
        )

        # Observed as open circles
        ax.scatter(
            x + offset, enc_data["obs_mean"], s=80, zorder=3,
            facecolors="none", edgecolors="black", linewidths=2,
            label=f"{enc} observed" if i == 0 else None,
        )

    ax.set_xlabel("Condition", fontsize=11)
    ax.set_ylabel("Proportion", fontsize=11)
    ax.set_title("Posterior Predictive Check", fontsize=12, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(conditions, fontsize=10)
    ax.set_ylim(0, 1)
    ax.set_xlim(-0.5, len(conditions) - 0.5)
    ax.axhline(0.5, color="gray", linestyle="--", alpha=0.4, linewidth=1)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    # Custom legend
    from matplotlib.lines import Line2D
    legend_elements = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor="none",
               markeredgecolor="black", markersize=8, markeredgewidth=2, label="Observed"),
        Line2D([0], [0], marker="s", color="w", markerfacecolor=enc_colors["short"],
               markeredgecolor="white", markersize=8, label="Short (predicted)"),
        Line2D([0], [0], marker="s", color="w", markerfacecolor=enc_colors["long"],
               markeredgecolor="white", markersize=8, label="Long (predicted)"),
    ]
    ax.legend(handles=legend_elements, loc="lower right", frameon=False)

    plt.tight_layout()
    plt.savefig(fig_dir / "ppc_check.png", dpi=150)
    plt.close()

    print(f"\nPPC plot saved to {fig_dir / 'ppc_check.png'}")

    return df_ppc  # Return full dataframe for downstream plots


def plot_calibration_scatter(
    df_ppc: pd.DataFrame,
    fig_dir: Path,
) -> None:
    """
    Plot calibration scatter: observed vs predicted proportion per session.

    Three-panel plot (one per condition: S, V, SV). Points should cluster
    around the diagonal if the model fits well.

    Parameters
    ----------
    df_ppc : pd.DataFrame
        DataFrame with columns: session, condition, encoding, p_obs, p_pred_mean,
        p_pred_lo, p_pred_hi (output from plot_ppc).
    fig_dir : Path
        Directory to save the plot.
    """
    fig_dir = Path(fig_dir)
    fig_dir.mkdir(parents=True, exist_ok=True)

    conditions = ["S", "V", "SV"]
    condition_names = {"S": "Semantic", "V": "Visual", "SV": "Mixed"}
    enc_colors = {"short": "#56B4E9", "long": "#D55E00"}

    fig, axes = plt.subplots(1, 3, figsize=(12, 4), sharex=True, sharey=True)

    for ax, cond in zip(axes, conditions):
        cond_data = df_ppc[df_ppc["condition"] == cond]

        for enc in ["short", "long"]:
            enc_data = cond_data[cond_data["encoding"] == enc]
            ax.scatter(
                enc_data["p_obs"], enc_data["p_pred_mean"],
                c=enc_colors[enc], alpha=0.6, s=40, edgecolors="white",
                linewidths=0.5, label=enc,
            )

        # Diagonal reference line
        ax.plot([0, 1], [0, 1], "k--", alpha=0.5, linewidth=1, zorder=0)

        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.set_aspect("equal")
        ax.set_title(condition_names[cond], fontsize=11, fontweight="bold")
        ax.set_xlabel("Observed proportion")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    axes[0].set_ylabel("Predicted proportion")
    axes[0].legend(title="Encoding", frameon=False, loc="lower right")

    plt.suptitle("Calibration: Observed vs Predicted (per session)", fontsize=12, y=1.02)
    plt.tight_layout()
    plt.savefig(fig_dir / "calibration_scatter.png", dpi=150, bbox_inches="tight")
    plt.close()

    print(f"Calibration scatter saved to {fig_dir / 'calibration_scatter.png'}")


def plot_caterpillar(
    df_ppc: pd.DataFrame,
    fig_dir: Path,
) -> None:
    """
    Plot caterpillar/forest plot: sessions ranked by predicted value with 90% HDI.

    Three-panel plot (one per condition: S, V, SV). Sessions are sorted by
    predicted mean within each condition. Observed values overlaid as points.

    Parameters
    ----------
    df_ppc : pd.DataFrame
        DataFrame with columns: session, condition, encoding, p_obs, p_pred_mean,
        p_pred_lo, p_pred_hi (output from plot_ppc).
    fig_dir : Path
        Directory to save the plot.
    """
    fig_dir = Path(fig_dir)
    fig_dir.mkdir(parents=True, exist_ok=True)

    conditions = ["S", "V", "SV"]
    condition_names = {"S": "Semantic", "V": "Visual", "SV": "Mixed"}
    enc_colors = {"short": "#56B4E9", "long": "#D55E00"}

    fig, axes = plt.subplots(1, 3, figsize=(14, 6), sharey=False)

    for ax, cond in zip(axes, conditions):
        cond_data = df_ppc[df_ppc["condition"] == cond].copy()

        # Sort sessions by mean predicted value (averaged across encodings)
        session_order = (
            cond_data.groupby("session")["p_pred_mean"]
            .mean()
            .sort_values()
            .index
        )

        # Assign y-positions
        session_y = {s: i for i, s in enumerate(session_order)}
        n_sessions = len(session_order)

        for enc_idx, enc in enumerate(["short", "long"]):
            enc_data = cond_data[cond_data["encoding"] == enc]
            y_offset = (enc_idx - 0.5) * 0.3  # Slight vertical offset

            y_positions = enc_data["session"].map(session_y).values + y_offset

            # 90% HDI bars
            ax.hlines(
                y_positions, enc_data["p_pred_lo"], enc_data["p_pred_hi"],
                colors=enc_colors[enc], alpha=0.4, linewidth=2,
            )

            # Predicted mean
            ax.scatter(
                enc_data["p_pred_mean"], y_positions,
                c=enc_colors[enc], s=20, zorder=3,
                edgecolors="white", linewidths=0.3,
            )

            # Observed values as open markers
            ax.scatter(
                enc_data["p_obs"], y_positions,
                facecolors="none", edgecolors=enc_colors[enc], s=25,
                linewidths=1.2, zorder=4, marker="o",
            )

        ax.axvline(0.5, color="gray", linestyle="--", alpha=0.4, linewidth=1)
        ax.set_xlim(0, 1)
        ax.set_ylim(-1, n_sessions)
        ax.set_title(condition_names[cond], fontsize=11, fontweight="bold")
        ax.set_xlabel("Proportion")
        ax.set_yticks([])
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_visible(False)

    axes[0].set_ylabel("Sessions (sorted by predicted mean)")

    # Custom legend
    from matplotlib.lines import Line2D
    legend_elements = [
        Line2D([0], [0], color=enc_colors["short"], linewidth=2, label="Short (90% HDI)"),
        Line2D([0], [0], color=enc_colors["long"], linewidth=2, label="Long (90% HDI)"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor="none",
               markeredgecolor="gray", markersize=6, markeredgewidth=1.2, label="Observed"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor="gray",
               markersize=6, label="Predicted"),
    ]
    fig.legend(handles=legend_elements, loc="upper right", bbox_to_anchor=(0.98, 0.95), frameon=False)

    plt.suptitle("Caterpillar Plot: Session-level Fits (sorted by prediction)", fontsize=12, y=1.0)
    plt.tight_layout()
    plt.savefig(fig_dir / "caterpillar_plot.png", dpi=150, bbox_inches="tight")
    plt.close()

    print(f"Caterpillar plot saved to {fig_dir / 'caterpillar_plot.png'}")


# %%
# simulate data and fit the mpt
if RUN_SIMULATION:
    # Paths for simulation traces
    sim_trace_dir = Path("./simulations/traces")
    sim_trace_dir.mkdir(parents=True, exist_ok=True)
    sim_trace_path = sim_trace_dir / "trace_simulation.nc"
    sim_ppc_path = sim_trace_dir / "ppc_simulation.nc"

    df, true = simulate_data(
        n_sessions=80,
        alpha=np.array([0.2, 0.3, 0.9, 0.5]),  # S_short, V_short, S_long, V_long
        beta=0.6,
        seed=42,
    )

    print("Simulated data:")
    print(df.head(12))
    print(f"\nTrue m_mu (prob): {true['m_mu']}")
    print(f"True b_mu (prob): {true['b_mu']:.3f}")
    print(f"True interaction (prob): {true['interaction']:.3f}")

    # Build and sample
    model = build_mpt(df)

    with model:
        trace = pm.sample(
            2000,
            tune=2000,
            chains=2,
            cores=1,  # cores=1 to avoid macOS multiprocessing issues
            target_accept=0.95,
            random_seed=42,
        )
        ppc_sim = pm.sample_posterior_predictive(trace, random_seed=42)

    # Save traces
    trace.to_netcdf(sim_trace_path)
    ppc_sim.to_netcdf(sim_ppc_path)
    print(f"\nSimulation traces saved to {sim_trace_dir}")

    # results
    print("\n" + "=" * 60)
    print("POSTERIOR SUMMARY (probability scale)")
    print("=" * 60)

    print("\nGroup-level memory (m_mu):")
    print(az.summary(trace, var_names=["m_mu"], kind="stats"))

    print(f"\nInteraction — true = {true['interaction']:.3f}:")
    print(az.summary(trace, var_names=["interaction"], kind="stats"))

    print(f"\nBias (b_mu = median, b_mean = population mean) — true b_mu = {true['b_mu']:.3f}:")
    print(az.summary(trace, var_names=["b_mu", "b_mean"], kind="stats"))

    # Generate plots
    fig_dir = Path("./figures/mpt/simulation")
    plot_diagnostics(trace, df, fig_dir, true_params=true)

    # Individual-level plots for simulation
    df_ppc_sim = plot_ppc(ppc_sim, df, fig_dir)
    plot_calibration_scatter(df_ppc_sim, fig_dir)
    plot_caterpillar(df_ppc_sim, fig_dir)

# %%
# Fit to observed data
print("\n" + "=" * 60)
print("FITTING OBSERVED DATA")
print("=" * 60)

# Paths for saving/loading traces
trace_dir = Path("./simulations/traces")
trace_dir.mkdir(parents=True, exist_ok=True)
trace_path = trace_dir / "trace_observed.nc"
ppc_path = trace_dir / "ppc_observed.nc"

# load
observed_data = load_data()

if RESAMPLE_OBSERVED or not trace_path.exists():
    print("\nSampling posterior...")

    # build
    model_obs = build_mpt(observed_data)

    # sample (cores=1 to avoid macOS multiprocessing issues)
    with model_obs:
        trace_obs = pm.sample(
            2000,
            tune=2000,
            chains=4,
            cores=1,
            target_accept=0.95,
            random_seed=42,
        )
        # posterior predictive check
        ppc = pm.sample_posterior_predictive(trace_obs, random_seed=42)

    # Save traces
    trace_obs.to_netcdf(trace_path)
    ppc.to_netcdf(ppc_path)
    print(f"\nTraces saved to {trace_dir}")

else:
    print(f"\nLoading traces from {trace_dir}...")
    trace_obs = az.from_netcdf(trace_path)
    ppc = az.from_netcdf(ppc_path)
    print("Traces loaded successfully.")

# results
print("\n" + "=" * 60)
print("POSTERIOR SUMMARY — OBSERVED DATA (probability scale)")
print("=" * 60)

print("\nGroup-level memory (m_mu):")
print(az.summary(trace_obs, var_names=["m_mu"], kind="stats"))

print("\nInteraction:")
print(az.summary(trace_obs, var_names=["interaction"], kind="stats"))

print("\nBias (b_mu = median participant, b_mean = population mean):")
print(az.summary(trace_obs, var_names=["b_mu", "b_mean"], kind="stats"))

# Generate plots
fig_dir_obs = Path("./figures/mpt/observed")
plot_diagnostics(trace_obs, observed_data, fig_dir_obs)

# %%
# Posterior predictive check and individual-level plots
df_ppc = plot_ppc(ppc, observed_data, fig_dir_obs)
plot_calibration_scatter(df_ppc, fig_dir_obs)
plot_caterpillar(df_ppc, fig_dir_obs)

