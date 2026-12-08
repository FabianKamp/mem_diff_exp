# %% 
# loading packages
import os
import json
import itertools 
import numpy as np
import pandas as pd
import pymc as pm
import matplotlib.pyplot as plt
import arviz as az
import statsmodels.formula.api as smf
from scipy.stats import ttest_rel
from scipy.stats import norm
import pingouin as pg 
import seaborn as sns

# %%
# set up the plotting

# colors 
color_dict = {
    "semantic": "#E69F00", 
    "visual": "#0072B2", 
    "mixed": "#009E73", 
    "difference": "#000000",
    "long": "#000000", 
    "short": "#7474744B", 
}

colors_palette = list(color_dict.values())
plt.rcParams['svg.fonttype'] = 'none'

sns.set_palette(colors_palette)
sns.set_theme(style="ticks")

# %%
#  set directories

# set working directory
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(os.path.dirname(script_dir))
SAVE = False

# %%
# load data - long term data
lm_data = pd.read_csv("./output_data/aggregated/aggregated_v1_lm.csv")

# load excluded sessions
with open("./output_data/excluded_sessions/exclude_sessions_v1.json", "r") as file:
    excluded = json.load(file)["to_exclude"]

lm_data = lm_data.loc[~lm_data.session_id.isin(excluded)]
print("n = ", lm_data.session_id.nunique())

lm_data["wm_test_condition"] = lm_data["condition_name"]
lm_data["wm_test_condition"] = lm_data["wm_test_condition"].replace("mixed", "not_tested")

lm_data = lm_data.assign(
    wm_test_condition = pd.Categorical(
        lm_data.wm_test_condition,
        categories=['not_tested', 'visual', 'semantic'],  
        ordered=True
    ),
    encoding_time = pd.Categorical(
        lm_data["time"].map({.4: "short", 2.: "long"}),
        categories=['short', 'long'],  
        ordered=True
    )
)

# %%
# condition difference
box = sns.boxplot(
    data=lm_data, 
    x="time", 
    y="accuracy", 
    hue="condition_name", 
    native_scale=True,
    showmeans = True,
    palette=colors_palette[:3],
    medianprops={'color': 'red', 'linewidth': 2},
    meanprops={'marker': 'o', 'markerfacecolor': 'red', 'markeredgecolor': 'white'}
    )
box.grid(alpha=.3)
box.set_xticks([.4,2])

# %%
# last point plot
sns.set_theme(style="ticks")
plt.figure(figsize=(6, 6))
bar = sns.pointplot(
    data=lm_data, 
    x="wm_test_condition", 
    y="dprime", 
    hue="time", 
    native_scale=True,
    palette=colors_palette[4:],
    errorbar=("ci", 95),
    dodge=0.1,
    markers="o",
    linestyles="-",
    capsize=0.1,              # same as barplot
    legend=False
)

bar.set_xlabel("Encoding Time (s)", fontsize=11)
bar.set_ylabel("d'", fontsize=11)

bar.yaxis.grid(False)
bar.xaxis.grid(False)

plt.tight_layout()

outname = "dprime_lm"
if SAVE:
    plt.savefig(f"figures/v1_final/{outname}.pdf", bbox_inches="tight")
    lm_data[["session_id", "time", "dprime", "wm_test_condition"]].to_csv(f"figures/v1_final/{outname}.csv", index=False)

# %% 
# 1. Repeated measures ANOVA
rm_anova = pg.rm_anova(
    data=lm_data, 
    dv='dprime', 
    within=['wm_test_condition', 'encoding_time'],
    subject='session_id'
    )
print(rm_anova)

# 2. Post-hoc pairwise comparisons with Cohen's d
posthocs = pg.pairwise_tests(
    data=lm_data, 
    dv='dprime',
    within=['wm_test_condition', 'encoding_time'],
    subject='session_id',
    effsize='cohen'
    )
print(posthocs)

# 3. Save results
if SAVE: 
    rm_anova.to_csv(f'results/v1/{outname}_rm_anova.csv')
    posthocs.to_csv(f'results/v1/{outname}_posthocs.csv')

# %% 
# testing effect 
# add a column with the dprime difference to baseline
testing_effect = lm_data[["session_id", "dprime", "wm_test_condition", "time", "encoding_time"]]
testing_effect = testing_effect.pivot(
    index = ["session_id", "encoding_time", "time"], 
    columns= "wm_test_condition", 
    values="dprime" 
).reset_index()

# baseline corrected
testing_effect["visual_bc"] = testing_effect.visual - testing_effect.not_tested
testing_effect["semantic_bc"] = testing_effect.semantic - testing_effect.not_tested

testing_effect = testing_effect.melt(
    id_vars=["session_id", "encoding_time", "time"], 
    value_vars=["visual_bc", "semantic_bc"], 
    var_name="wm_test_condition", 
    value_name="delta_dprime"
)

testing_effect["wm_test_condition"] = (
    testing_effect
    .wm_test_condition
    .map(dict(semantic_bc="semantic", visual_bc="visual"))
)


# %% 
# SIMPLE BAR PLOT - restest effect
bar = plt.figure(figsize=(7,5))
sns.barplot(
    data=testing_effect,
    x="wm_test_condition",
    y="delta_dprime",
    hue="encoding_time",
    hue_order=["long", "short"],
    order=["semantic", "visual"],
    palette=color_dict,
    errorbar={"ci",95},
    capsize=0.3,
    err_kws={"linewidth": 1.5}
)

bar.suptitle("RETEST EFFECT")
outname = "retest_effect_barplot"
bar.savefig(f"figures/v1_final/{outname}.pdf", bbox_inches="tight", facecolor="white")

# %% 
# horizontal plot 
fig, ax = plt.subplots(figsize=(6, 3))

# background bars (no error bars)
sns.barplot(
    data=testing_effect,
    x="dprime",
    y="encoding_time",
    hue="wm_test_condition",
    order=["long encoding", "short encoding"],
    hue_order=["semantic", "visual"],
    palette=color_dict,
    errorbar=None,
    orient="h",
    alpha=.5,
    ax=ax
)

# forest plot overlay (points + CI)
sns.pointplot(
    data=testing_effect,
    x="encoding_time",
    y="dprime",
    hue="wm_test_condition",
    order=["long encoding", "short encoding"],
    hue_order=["semantic", "visual"],
    palette=color_dict,
    errorbar=("ci", 95),
    capsize=0,
    err_kws={"linewidth": 2.5},
    markers="o",
    markersize=12,
    markeredgecolor="white",
    markeredgewidth=1.5,
    linestyles="none",
    dodge=0.4,
    ax=ax
)

ax.set_xlabel("testing effect [delta d']")
ax.set_ylabel("encoding time")
# keep only first two legend entries
handles, labels = ax.get_legend_handles_labels()
ax.legend(handles[:2], labels[:2], title="wm test", bbox_to_anchor=(1.02, 1), loc="upper left")
outname = "interaction_barplot"

# %% 
# RETEST EFFECT
# 1. Repeated measures ANOVA

rm_anova = pg.rm_anova(
    data=testing_effect, 
    dv='dprime', 
    within=['wm_test_condition', 'encoding_time'],
    subject='session_id'
    )
print(rm_anova)
print("\n\n")

# 2. Post-hoc pairwise comparisons with Cohen's d
posthocs = pg.pairwise_tests(
    data=testing_effect, 
    dv='dprime',
    within=['wm_test_condition', 'encoding_time'],
    subject='session_id',
    effsize='cohen'
    )
print(posthocs)

# 3. Save results
if SAVE: 
    rm_anova.to_csv(f'results/v1/{outname}_rm_anova.csv')
    posthocs.to_csv(f'results/v1/{outname}_posthocs.csv')

# %% 
# residual plot 
res_df = pd.read_csv("./figures/v1_final/lm_residuals.csv")

fig, (a,b) = plt.subplots(1,2,figsize=(6,4), sharex=True, sharey=True)
sns.regplot(
    data=res_df, 
    x="resid_semantic",
    y="resid_lm_visual", 
    color=colors_palette[1],
    ax=a
)

sns.regplot(
    data=res_df, 
    x="resid_visual",
    y="resid_lm_semantic", 
    color=colors_palette[2],
    ax=b
)
# %%
# trial by trial predictions

# Load data
long_data = pd.read_csv("./output_data/long/combined_data.csv")
long_data = long_data[~long_data["session_id"].isin(excluded)]

# Summary for plotting
lm_by_wm_accuracy = (
    long_data
    .query("condition_name != 'mixed'")
    .dropna(subset=["correct_wm"])
    .groupby(["session_id", "condition_name", "correct_wm"], as_index=False)
    .agg(correct_lm=("correct_lm", "mean"))
)

# Set condition order
lm_by_wm_accuracy["condition_name"] = pd.Categorical(
    lm_by_wm_accuracy["condition_name"], 
    categories=["visual", "semantic"]
)

# Plot
palette = {"semantic": "#EF5350", "visual": "#26C6DA"}
fig = plt.figure(figsize=(6,6))
point = sns.pointplot(
    data=lm_by_wm_accuracy,
    x="correct_wm",
    y="correct_lm",
    hue="condition_name",
    palette=palette,
    errorbar=("ci", 95),
    dodge=0.1,
    markers="o",
    linestyles="-",
    capsize=0.1,              # same as barplot
    legend=False
)
point.set_ylim(0.5, None)
point.set_yticks(np.arange(.5,.9,.1))

outname = "correct_lm_trials"
if SAVE:
    plt.savefig(f"figures/v1_final/{outname}.pdf", bbox_inches="tight")
# %%

import json
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

# Load excluded sessions
with open("./output_data/excluded_sessions/exclude_sessions_v1.json") as f:
    excluded = json.load(f)["to_exclude"]

# Load data
long_data = pd.read_csv("./output_data/long/combined_data.csv")
long_data = long_data[~long_data["session_id"].isin(excluded)]

# Summary for plotting
lm_by_wm_accuracy = (
    long_data
    .query("condition_name != 'mixed'")
    .dropna(subset=["correct_wm"])
    .groupby(["session_id", "condition_name", "correct_wm"], as_index=False)
    .agg(correct_lm=("correct_lm", "mean"))
)

# Set condition order
lm_by_wm_accuracy["condition_name"] = pd.Categorical(
    lm_by_wm_accuracy["condition_name"],
    categories=["visual", "semantic"]
)

# Convert correct_wm to descriptive labels
lm_by_wm_accuracy["correct_wm"] = lm_by_wm_accuracy["correct_wm"].map({True: "correct", False: "incorrect"})

# Plot
ax = sns.barplot(
    data=lm_by_wm_accuracy,
    x="correct_lm",
    y="correct_wm",
    hue="condition_name",
    palette=color_dict,
    errorbar=None,
    alpha=0.4,
    orient="h",
    legend=False
)

sns.pointplot(
    data=lm_by_wm_accuracy,
    x="correct_lm",
    y="correct_wm",
    hue="condition_name",
    # order=["True", "False"],
    # hue_order=["semantic", "visual"],
    palette=color_dict,
    errorbar=("ci", 95),
    capsize=0,
    err_kws={"linewidth": 2.5},
    markers="o",
    markersize=12,
    markeredgecolor="white",
    markeredgewidth=1.5,
    linestyles="none",
    dodge=0.4,
    ax=ax, 
)

ax.set_xlim(0.5, 1)

outname = "correct_lm_trials"
if SAVE:
    plt.savefig(f"figures/v1_final/{outname}.pdf", bbox_inches="tight")


# %%
df = long_data.copy()
df[["correct_wm", "correct_lm"]] = df[["correct_wm", "correct_lm"]].fillna(0).astype(int)


df = (df
    .groupby(["session_id", "condition_name", "encoding_time"])[["correct_wm", "correct_lm"]]
    .mean()
    .reset_index()
    .pivot(index=["session_id", "encoding_time"], columns="condition_name")
    .pipe(lambda d: d.set_axis(['_'.join(c) for c in d.columns], axis=1))
    .loc[:,[("correct_wm_semantic"), ("correct_wm_visual"), ("correct_lm_mixed")]]
    .rename(columns=dict(
        correct_wm_semantic="hitr_wms", 
        correct_wm_visual="hitr_wmv", 
        correct_lm_mixed="hitr_lm"))
    .assign(
        wm_diff=lambda x: x["hitr_wms"] - x["hitr_wmv"],
        wm_sum=lambda x: x["hitr_wms"] + x["hitr_wmv"]
    )
    .reset_index()
)

# %%
# sns.pairplot(df[["correct_wm", "correct_lm", "encoding_time"]])

# Or with vars parameter:
# sns.pairplot(df, vars=["hitr_wms", "hitr_wmv", "hitr_lm"], hue="encoding_time")
sns.pairplot(df, vars=["hitr_wms", "hitr_lm", "hitr_wmv"], hue="encoding_time", kind="reg")

import pingouin as pg
pg.pairwise_corr(df, columns=["hitr_wms", "hitr_wmv", "hitr_lm"])


# %%
