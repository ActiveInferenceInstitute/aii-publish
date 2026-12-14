---
title: When does a belief attain the evidence bound?
lang: en
---

# From a joint law to a posterior {#sec:evidence subtitle="Which assumptions make the bound exact?"}

Fix a finite state space. For the observed outcome $o$, assume
$p(o,s)>0$ at each state. A normalized belief $q$ may assign zero
probability to a state. We omit those terms in all sums.

::: {.definition #def:evidence title="Evidence"}
The marginal probability of the observed outcome is

$$p(o)=\sum_s p(o,s).$$ {#eq:marginal}
:::

By [@def:evidence] the denominator in $p(s\mid o)=p(o,s)/p(o)$
is positive. In particular, the posterior has full support.
The bound in [@thm:bound] follows by expanding [@eq:vfe].

::: {.theorem #thm:bound title="Variational free energy"}
For this fixed observation, the unique minimizer of variational free
energy over all beliefs is $q(s)=p(s\mid o)$.
:::

Indeed, substitution of the posterior yields

$$
F[q] = \sum_s q(s)\log\frac{q(s)}{p(o,s)}
     = -\log p(o) + D_{\mathrm{KL}}(q\Vert p(\cdot\mid o)).
$$ {#eq:vfe}

The divergence is nonnegative with equality exactly when the two
distributions agree. A restricted family may exclude the posterior.

## A two-state check {#sec:check}

Take joint masses $0.30$ and $0.20$ for the observed outcome. By
[@eq:marginal] the evidence is $0.50$. Posterior weights $0.60$ and
$0.40$ give the minimum $\log 2$ nats. This calculation concerns a
fixed observation. Comparing policies requires a separate objective.
