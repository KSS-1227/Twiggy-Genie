import { useEffect, useState } from "react";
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
  participants: {
    own: boolean;
    host: boolean;
    items: Item[];
    subtotal_paise: number;
  }[];
};

export function GroupOrdering({ transferred }: { transferred: () => void }) {
  const [id, select] = useState("");
  const [token, setToken] = useState("");
  const [group, setGroup] = useState<Group>();
  const [link, setLink] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [browse, setBrowse] = useState(false);
  const [approval, setApproval] = useState<Group>();
  const path = "groups/" + id;

  useEffect(() => {
    select(localStorage.getItem("twiggy-group") || "");
    setToken(
      new URLSearchParams(location.hash.slice(1)).get("group-invite") || "",
    );
  }, []);

  useEffect(() => {
    if (!id) return;
    const control = new AbortController();
    const refresh = () =>
      api<Group>(path, "GET", undefined, control.signal)
        .then((next) =>
          setGroup((prev) =>
            prev?.id === next.id && prev.version > next.version ? prev : next,
          ),
        )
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
    setGroup(undefined);
    setApproval(undefined);
    setLink("");
    select(next);
    localStorage.setItem("twiggy-group", next);
    history.replaceState(null, "", location.pathname + location.search);
  }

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
    <section className="groupPage">
      <h1>Group order</h1>
      {error && <p role="alert">{error}</p>}
      <div className="groupActions">
        <button
          disabled={busy}
          onClick={() =>
            action(async () => {
              open((await api<{ id: string }>("groups", "POST")).id);
            })
          }
        >
          Start a group
        </button>
        {token && (
          <button
            disabled={busy}
            onClick={() =>
              action(async () => {
                open(
                  (await api<{ id: string }>("groups/join", "POST", { token }))
                    .id,
                );
                setToken("");
              })
            }
          >
            Join invited group
          </button>
        )}
      </div>
      {group && (
        <>
          {group.closed ? (
            <p>This cart was transferred for checkout.</p>
          ) : (
            group.host && (
              <div className="groupActions">
                <button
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
                >
                  Generate invitation
                </button>
                <button
                  disabled={busy}
                  onClick={() =>
                    action(async () => {
                      await api(path + "/invite", "DELETE");
                      setLink("");
                    })
                  }
                >
                  Revoke invitation
                </button>
                {link && (
                  <input
                    aria-label="Invitation link"
                    readOnly
                    value={link}
                    onFocus={(e) => e.target.select()}
                  />
                )}
              </div>
            )
          )}
          {group.participants.map((person, i) => (
            <div className="groupParticipant" key={i}>
              <h2>
                {person.own ? "Your items" : person.host ? "Host" : "Guest"}
              </h2>
              {person.items.map((item) => (
                <div className="groupLine" key={item.id}>
                  <span>
                    {item.quantity} × {item.name}
                  </span>
                  <span>{money(item.subtotal_paise / 100)}</span>
                  {person.own && !group.closed && (
                    <div className="groupActions">
                      <button
                        disabled={busy}
                        aria-label={"Decrease " + item.name}
                        onClick={() => quantity(item.id, item.quantity - 1)}
                      >
                        −
                      </button>
                      <button
                        disabled={busy}
                        aria-label={"Increase " + item.name}
                        onClick={() => quantity(item.id, item.quantity + 1)}
                      >
                        +
                      </button>
                      <button
                        disabled={busy}
                        onClick={() => quantity(item.id, 0)}
                      >
                        Remove
                      </button>
                    </div>
                  )}
                </div>
              ))}
              <p>
                Subtotal <strong>{money(person.subtotal_paise / 100)}</strong>
              </p>
            </div>
          ))}
          <p className="groupTotal">
            Group total <strong>{money(group.total_paise / 100)}</strong>
          </p>
          {!group.closed && (
            <div className="groupActions">
              <button onClick={() => setBrowse(!browse)}>
                {browse ? "Hide menu" : "Browse dishes"}
              </button>
              {group.host &&
                group.participants.some(
                  (person) => person.items.length > 0,
                ) && (
                  <button disabled={busy} onClick={() => setApproval(group)}>
                    Review transfer
                  </button>
                )}
            </div>
          )}
          {approval && !group.closed && (
            <div className="groupParticipant">
              <p>
                Move {money(approval.total_paise / 100)} of group items into
                your empty personal cart? Checkout requires separate
                confirmation.
              </p>
              <div className="groupActions">
                <button onClick={() => setApproval(undefined)} disabled={busy}>
                  Cancel
                </button>
                <button
                  disabled={
                    busy ||
                    approval.version !== group.version ||
                    approval.total_paise !== group.total_paise
                  }
                  onClick={() =>
                    action(async () => {
                      await api(path + "/transfer", "POST", {
                        approved: true,
                        version: approval.version,
                        total_paise: approval.total_paise,
                      });
                      transferred();
                    })
                  }
                >
                  Approve transfer
                </button>
              </div>
            </div>
          )}
          {browse && !group.closed && (
            <Explore
              add={(dish) => {
                const item = group.participants
                  .find((person) => person.own)
                  ?.items.find((line) => line.id === dish.dish_id);
                quantity(dish.dish_id, (item?.quantity || 0) + 1);
              }}
            />
          )}
        </>
      )}
    </section>
  );
}
