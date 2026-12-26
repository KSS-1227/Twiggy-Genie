import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Check,
  Copy,
  Link2,
  Minus,
  Plus,
  ShoppingBag,
  Trash2,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { api, money } from "../lib/commerce";
import { Explore } from "./browse";

type Item = {
  id: string;
  name: string;
  quantity: number;
  subtotal_paise: number;
};

type Group = {
  id: string;
  version: number;
  closed: boolean;
  host: boolean;
  total_paise: number;
  budget_paise: number | null;
  remaining_paise: number | null;
  restaurant?: {id: string; name: string} | null;
  participants: {
    label: string;
    diet: string | null;
    own: boolean;
    host: boolean;
    items: Item[];
    subtotal_paise: number;
  }[];
};

export function GroupOrdering({ transferred, checkout }: { transferred: () => Promise<void>; checkout: () => void }) {
  const [id, select] = useState("");
  const [token, setToken] = useState("");
  const [attempt, retryJoin] = useState(0);
  const [group, setGroup] = useState<Group>();
  const [link, setLink] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [browse, setBrowse] = useState(false);
  const [approval, setApproval] = useState<Group>();
  const [editingBudget, setEditingBudget] = useState(false);
  const shortfall = Math.max(0, -(group?.remaining_paise ?? 0));
  const submitting = useRef(false);
  const path = "groups/" + id;

  useEffect(() => {
    const readInvitation = () => {
      const invite = new URLSearchParams(location.hash.slice(1)).get("group-invite");
      setEditingBudget(false);
      setToken(invite || "");
      setGroup(undefined);
      setApproval(undefined);
      setBrowse(false);
      setLink("");
      setError("");
      // An invitation takes precedence over a previously visited basket.
      select(invite ? "" : sessionStorage.getItem("twiggy-group") ?? localStorage.getItem("twiggy-group") ?? "");
    };
    const t = setTimeout(readInvitation, 0);
    window.addEventListener("hashchange", readInvitation);
    return () => {
      clearTimeout(t);
      window.removeEventListener("hashchange", readInvitation);
    };
  }, []);

  useEffect(() => {
    if (!id) return;
    const control = new AbortController();
    const refresh = () =>
      api<Group>(path, "GET", undefined, control.signal)
        .then((next) => {
          if (control.signal.aborted) return;
          setGroup((prev) =>
            prev?.id === next.id && prev.version > next.version ? prev : next,
          );
        })
        .catch(() => {
          if (!control.signal.aborted)
            setError("Could not refresh the group cart.");
        });
    void refresh();
    const timer = setInterval(refresh, 2000);
    return () => {
      control.abort();
      clearInterval(timer);
    };
  }, [id, path]);

  async function action(run: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await run();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Group request failed.");
    } finally {
      setBusy(false);
    }
  }

  function open(next: string) {
    setEditingBudget(false);
    setGroup(undefined);
    setApproval(undefined);
    setLink("");
    setToken("");
    setBrowse(false);
    select(next);
    sessionStorage.setItem("twiggy-group", next);
    localStorage.setItem("twiggy-group", next);
    history.replaceState(null, "", location.pathname + location.search);
  }

  useEffect(() => {
    if (!token) return;
    const control = new AbortController();
    setBusy(true);
    setError("");
    api<{ id: string }>("groups/join", "POST", { token }, control.signal)
      .then(({ id }) => {
        if (!control.signal.aborted) open(id);
      })
      .catch((err) => {
        if (!control.signal.aborted)
          setError(err instanceof Error ? err.message : "Could not join the group.");
      })
      .finally(() => {
        if (!control.signal.aborted) setBusy(false);
      });
    return () => {
      control.abort();
      setBusy(false);
    };
  }, [token, attempt]);

  function quantity(dish: string, count: number) {
    if (!group || busy) return;
    setApproval(undefined);
    void action(async () => {
      const next = await api<Group>(path + "/items/" + dish, "PUT", {
        quantity: count,
        version: group.version,
      });
      setGroup((prev) => (prev && prev.version > next.version ? prev : next));
    });
  }

  return (
    <section className="mx-auto max-w-4xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-[#1e1916] sm:text-3xl">
            Group order
          </h1>
          <p className="mt-1 text-sm text-[#6c625b]">
            Share a live basket with friends or teammates, then transfer items
            to checkout.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              action(async () => {
                open((await api<{ id: string }>("groups", "POST")).id);
              })
            }
            className="primary px-4"
          >
            <Users size={16} /> Start a group
          </button>
          {token && error && (
            <button
              type="button"
              disabled={busy}
              onClick={() => retryJoin((value) => value + 1)}
              className="border border-[#c94210] bg-[#fdf0e8] px-4 text-[#9e3009]"
            >
              <UserPlus size={16} /> Retry joining
            </button>
          )}
        </div>
      </div>

      {token && !group && !error && (
        <div className="rounded-2xl border border-[#f2cab6] bg-[#fdf0e8] p-5">
          <h2 className="text-base font-extrabold text-[#1e1916]">
            Joining your group…
          </h2>
        </div>
      )}

      {error && !approval && (
        <p
          role="alert"
          className="rounded-xl border border-[#f5c2c7] bg-[#fef2f2] p-3.5 text-sm font-medium text-[#991b1b]"
        >
          {error}
        </p>
      )}

      {!group && !token && (
        <div className="rounded-2xl border border-[#e7ddd0] bg-white p-8 text-center shadow-[var(--shadow-sm)]">
          <div className="mx-auto inline-grid h-14 w-14 place-items-center rounded-2xl bg-[#fdf0e8] text-[#c94210]">
            <Users size={26} />
          </div>
          <h2 className="mt-3 text-lg font-extrabold text-[#1e1916]">
            Order together in real time
          </h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-[#6c625b]">
            Start a group session to get an invitation link. Everyone adds
            their own dishes, and the host reviews before transferring to
            checkout.
          </p>
        </div>
      )}

      {group && (
        <div className="space-y-4">
          <h2 className="text-xl font-extrabold">{group.restaurant?.name || "Choose a restaurant to start"}</h2>
          {group.closed ? (
            <div className="rounded-2xl border border-[#bbf7d0] bg-[#f0fdf4] p-4 text-sm font-semibold text-[#166534]">
              {group.participants.some((person) => person.items.length)
                ? "This cart was transferred for checkout."
                : "This group has ended."}
              {group.host && group.total_paise > 0 && <button type="button" className="primary ml-3 px-3" onClick={checkout}>Proceed to checkout</button>}
            </div>
          ) : (
            group.host && (
              <div className="rounded-2xl border border-[#e7ddd0] bg-white p-4 shadow-[var(--shadow-sm)]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-extrabold text-[#1e1916]">
                      Invite teammates
                    </h2>
                    <p className="text-xs text-[#6c625b]">
                      Anyone with this link can join and add dishes from the
                      same restaurant.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        action(async () => {
                          const invite = await api<{ token: string }>(
                            path + "/invite",
                            "POST",
                          );
                          setLink(
                            location.origin + "/#group-invite=" + invite.token,
                          );
                        })
                      }
                      className="border border-[#e7ddd0] bg-[#faf6f0] px-3.5 text-xs font-bold text-[#3f3732] hover:bg-[#f2e8da]"
                    >
                      <Link2 size={14} /> Generate invitation
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        action(async () => {
                          await api(path + "/invite", "DELETE");
                          setLink("");
                        })
                      }
                      className="border border-[#e7ddd0] bg-white px-3.5 text-xs font-semibold text-[#756a62] hover:bg-[#fef2f2] hover:text-[#b91c1c]"
                    >
                      <X size={14} /> Revoke invitation
                    </button>
                  </div>
                </div>

                {link && (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <input
                      aria-label="Invitation link"
                      readOnly
                      value={link}
                      onFocus={(e) => e.target.select()}
                      className="flex-1 bg-[#faf6f0] text-xs font-medium text-[#3f3732]"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        void navigator.clipboard?.writeText(link);
                        setCopied(true);
                        setTimeout(() => setCopied(false), 1800);
                      }}
                      className="border border-[#e7ddd0] bg-white px-3 text-xs font-semibold text-[#3f3732]"
                    >
                      {copied ? <Check size={14} /> : <Copy size={14} />}
                      {copied ? "Copied" : "Copy"}
                    </button>
                  </div>
                )}
              </div>
            )
          )}

          {/* Participants */}
          <div id="group-basket" className="space-y-3">
            {group.participants.map((person, i) => (
              <div
                className="rounded-2xl border border-[#e7ddd0] bg-white p-4 shadow-[var(--shadow-sm)]"
                key={i}
              >
                <div className="flex items-center justify-between gap-2 border-b border-[#f0e8dc] pb-2.5">
                  <div className="flex items-center gap-2">
                    <span className="inline-grid h-7 w-7 place-items-center rounded-full bg-[#fdf0e8] text-xs font-bold text-[#c94210]">
                      {person.own ? "Y" : person.host ? "H" : "G"}
                    </span>
                    <h2 className="text-sm font-extrabold text-[#1e1916]">
                      {person.own ? "Your items" : person.label}
                      <small className="ml-2">{person.own ? person.label + " · " : ""}{person.diet}</small>
                    </h2>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="tabular text-sm font-bold text-[#1e1916]">
                      Subtotal {money(person.subtotal_paise / 100)}
                    </span>
                    {person.own && !person.host && !group.closed && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          const hasItems = person.items.length > 0;
                          if (
                            confirm(
                              hasItems
                                ? `Leave this group? Your ${person.items.length} item(s) will be removed and other members will see the updated total.`
                                : "Leave this group?",
                            )
                          ) {
                            action(async () => {
                              await api(path + "/leave", "DELETE");
                              open("");
                            });
                          }
                        }}
                        className="border border-[#f5c2c7] bg-[#fef2f2] px-2.5 py-1 text-xs font-semibold text-[#b91c1c] hover:bg-[#fee2e2]"
                      >
                        Leave group
                      </button>
                    )}
                  </div>
                </div>

                {!person.items.length ? (
                  <p className="pt-3 text-xs text-[#756a62]">
                    No items added yet.
                  </p>
                ) : (
                  <div className="divide-y divide-[#f5efe6]">
                    {person.items.map((item) => (
                      <div
                        className="flex flex-wrap items-center justify-between gap-2 py-2.5"
                        key={item.id}
                      >
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm font-semibold text-[#1e1916]">
                            {item.quantity} × {item.name}
                          </p><small>{group.restaurant?.name}</small>
                        </div>
                        <span className="tabular text-sm font-bold text-[#1e1916]">
                          {money(item.subtotal_paise / 100)}
                        </span>
                        {person.own && !group.closed && (
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              disabled={busy}
                              aria-label={"Decrease " + item.name}
                              onClick={() => quantity(item.id, item.quantity - 1)}
                              className="min-h-[34px] border border-[#e7ddd0] bg-[#faf6f0] px-2.5"
                            >
                              <Minus size={13} />
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              aria-label={"Increase " + item.name}
                              onClick={() => quantity(item.id, item.quantity + 1)}
                              className="min-h-[34px] border border-[#e7ddd0] bg-[#faf6f0] px-2.5"
                            >
                              <Plus size={13} />
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => quantity(item.id, 0)}
                              className="min-h-[34px] border border-[#e7ddd0] bg-white px-2.5 text-xs text-[#b91c1c] hover:bg-[#fef2f2]"
                            >
                              <Trash2 size={13} /> Remove
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* Group Total & Actions */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#e7ddd0] bg-white p-4 shadow-[var(--shadow-sm)]">
            <div>
              <span className="text-xs font-semibold uppercase tracking-wider text-[#756a62]">
                Group total
              </span>
              <p className="tabular text-2xl font-extrabold text-[#c94210]">
                {money(group.total_paise / 100)}
              </p>
              <p className="text-sm">Active group budget {group.budget_paise == null ? "Not set" : money(group.budget_paise / 100)}</p>
              <p className="text-sm">Remaining budget {group.remaining_paise == null ? "—" : money(group.remaining_paise / 100)}</p>
              {group.host && !group.closed && !editingBudget && (
                <button type="button" disabled={busy} onClick={() => {
                  setApproval(undefined);
                  setEditingBudget(true);
                }}>{shortfall ? "Update budget" : "Edit budget"}</button>
              )}
              {group.host && !group.closed && editingBudget && (
                <form className="flex flex-wrap gap-2 mt-2" onSubmit={(event) => {
                  event.preventDefault();
                  const value = new FormData(event.currentTarget).get("budget");
                  const paise = Math.round(Number(value) * 100);
                  if (!Number.isSafeInteger(paise)) {
                    setError("Enter a valid group budget.");
                    return;
                  }
                  void action(async () => {
                    const next = await api<Group>(path + "/budget", "PATCH", {
                      version: group.version, budget_paise: paise,
                    });
                    setGroup(prev => prev && prev.version > next.version ? prev : next);
                    setEditingBudget(false);
                  });
                }}>
                  <label>Group budget (₹)
                    <input name="budget" type="number" min="0" step="0.01" required
                      defaultValue={group.budget_paise == null ? "" : group.budget_paise / 100} />
                  </label>
                  <button type="submit" className="primary px-3" disabled={busy}>Save budget</button>
                  <button type="button" disabled={busy} onClick={() => setEditingBudget(false)}>Cancel</button>
                </form>
              )}
              {shortfall > 0 && !group.closed && (
                <div role="alert" className="text-sm text-[#991b1b]">
                  Group total exceeds the budget by {money(shortfall / 100)}.
                  <button type="button" onClick={() => {
                    setApproval(undefined);
                    setEditingBudget(false);
                    document.getElementById("group-basket")?.scrollIntoView();
                  }}>Edit group basket</button>
                </div>
              )}
            </div>

            {!group.closed && (
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setBrowse(!browse)}
                  className="border border-[#e7ddd0] bg-[#faf6f0] px-4 text-sm font-semibold text-[#3f3732]"
                >
                  <ShoppingBag size={15} />
                  {browse ? "Hide menu" : "Browse dishes"}
                </button>
                {group.host &&
                  group.participants.some((person) => person.items.length > 0) && (
                    <button
                      type="button"
                      disabled={busy || shortfall > 0 || editingBudget}
                      onClick={() => setApproval(group)}
                      className="primary px-5"
                    >
                      Review transfer <ArrowRight size={15} />
                    </button>
                  )}
                {group.host && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      if (
                        confirm(
                          "End this group session? All items will be cleared and no one can add more dishes.",
                        )
                      ) {
                        action(async () => {
                          await api(path, "DELETE");
                          open("");
                        });
                      }
                    }}
                    className="border border-[#f5c2c7] bg-[#fef2f2] px-4 text-xs font-semibold text-[#b91c1c] hover:bg-[#fee2e2]"
                  >
                    End group
                  </button>
                )}
              </div>
            )}
          </div>

          {approval && !group.closed && (
            <div className="rounded-2xl border border-[#f2cab6] bg-[#fdf0e8] p-5">
              <h3 className="text-base font-extrabold text-[#1e1916]">
                Confirm group cart transfer
              </h3>
              <p className="mt-1 text-sm text-[#4a423d]">
                Move {money(approval.total_paise / 100)} of group items into
                your empty personal cart? Checkout requires separate
                confirmation.
                {approval.budget_paise != null && ` Group budget ${money(approval.budget_paise / 100)}.`}
              </p>
              {error && <p role="alert" className="text-red-800">{error}</p>}
              {group.version !== approval.version && <button type="button" onClick={() => setApproval(group)}>Basket changed. Review updated total</button>}
              <div className="mt-4 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setApproval(undefined)}
                  disabled={busy}
                  className="border border-[#e7ddd0] bg-white px-4"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="primary px-5"
                  disabled={
                    busy ||
                    shortfall > 0 ||
                    approval.version !== group.version ||
                    approval.total_paise !== group.total_paise
                  }
                  onClick={() =>
                    action(async () => {
                      if (submitting.current) return;
                      submitting.current = true;
                      try {
                      const result = await api<Group>(path + "/transfer", "POST", {
                        approved: true,
                        version: approval.version,
                        total_paise: approval.total_paise,
                      });
                      setGroup(result);
                      setApproval(undefined);
                      await transferred();
                      } finally {submitting.current = false;}
                    })
                  }
                >
                  {busy ? "Transferring…" : "Approve transfer"}
                </button>
              </div>
            </div>
          )}

          {browse && !group.closed && (
            <div className="rounded-2xl border border-[#e7ddd0] bg-[#faf6f0] p-4">
              <Explore
                key={group.restaurant?.id || "all"}
                restaurant={group.restaurant || undefined}
                add={(dish) => {
                  const item = group.participants
                    .find((person) => person.own)
                    ?.items.find((line) => line.id === dish.dish_id);
                  quantity(dish.dish_id, (item?.quantity || 0) + 1);
                }}
              />
            </div>
          )}
        </div>
      )}
    </section>
  );
}
