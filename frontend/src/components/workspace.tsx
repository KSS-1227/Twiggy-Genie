"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Menu,
  ShoppingBag,
  Plus,
  Compass,
  Receipt,
  MapPin,
  Send,
  MessageCircle,
  UserRound,
  LogOut,
  Trash2,
  X,
} from "lucide-react";
import { api, Cart, Dish, Profile, Reply, money } from "../lib/commerce";
import { VoiceInput, Speak } from "./voice";
import { Tracking } from "./tracking";
import { readEvents, labels } from "../lib/events";
import { Brand, Food, Illustration } from "./food";
import { Login, Settings } from "./account";
import { Explore, Orders } from "./browse";
import { GroupOrdering } from "./group";
type Message = { role: string; content: string; reply?: Reply };
type Conv = { conversation_id: string; created_at: string };
export default function Workspace() {
  const [profile, ProfileState] = useState<Profile | null | undefined>(
      undefined,
    ),
    [view, V] = useState("Genie"),
    [cart, C] = useState<Cart | null>(null),
    [list, L] = useState<Conv[]>([]),
    [cid, Id] = useState<string | null>(null),
    [messages, S] = useState<Message[]>([]),
    [input, I] = useState(""),
    [busy, B] = useState(false),
    [notice, N] = useState(""),
    [nav, Nav] = useState(false),
    [sheet, Sheet] = useState(false),
    [compact, Compact] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const [progress, P] = useState<string[]>([]),
    [draft, D] = useState(""),
    [picks, F] = useState<Dish[]>([]);
  useEffect(() => {
    if (new URLSearchParams(location.hash.slice(1)).has("group-invite")) V("Group order");
    return () => controller.current?.abort();
  }, []);
  const [voiceLang, VL] = useState("en-IN"),
    [autoVoice, AV] = useState(false);
  const lock = useRef(false),
    bottom = useRef<HTMLDivElement>(null),
    [retry, setRetry] = useState<{ id: string; text: string } | null>(null),
    cartRev = useRef(0);
  const sync = useCallback(async () => {
    const seq = ++cartRev.current;
    const data = await api<Cart>("cart");
    if (seq === cartRev.current) C(data);
  }, []);
  const [hasHistory, setHasHistory] = useState(false);
  const init = useCallback(async () => {
    try {
      const p = await api<Profile>("profile");
      ProfileState(p);
      void api<{ items: { status: string }[] }>("orders?page_size=5")
        .then((history) =>
          setHasHistory(
            history.items.some((order) => order.status === "DELIVERED"),
          ),
        )
        .catch(() => setHasHistory(false));
      if (!p.city) V("Profile");
      await Promise.all([sync(), api<Conv[]>("conversations").then(L)]);
    } catch (e) {
      if (e instanceof Error && e.message === "Please sign in.")
        ProfileState(null);
      else N("Could not load your workspace. Please retry.");
    }
  }, [sync]);
  useEffect(() => {
    void Promise.resolve().then(init);
  }, [init]);
  useEffect(() => {
    if (!profile) return;
    const update = () => {
      if (!lock.current) void sync().catch(() => N("Cart refresh failed."));
    };
    window.addEventListener("focus", update);
    return () => window.removeEventListener("focus", update);
  }, [profile, sync]);
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [messages, busy]);
  async function run(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    B(true);
    N("");
    try {
      await fn();
    } catch (e) {
      N(e instanceof Error ? e.message : "Request failed.");
    } finally {
      lock.current = false;
      B(false);
    }
  }
  function chat(text: string) {
    if (!text.trim()) return;
    void run(async () => {
      V("Genie");
      Sheet(false);
      Nav(false);
      const prev = retry;
      const id = prev?.text === text ? prev.id : crypto.randomUUID();
      setRetry({ id, text });
      if (prev?.id !== id) S((m) => [...m, { role: "user", content: text }]);
      I("");
      const payload = {
        conversation_id: cid,
        message: text,
        client_message_id: id,
      };
      P([]);
      D("");
      F([]);
      controller.current = new AbortController();
      let r: Reply | undefined;
      try {
        if (typeof ReadableStream === "undefined") {
          r = await api<Reply>("chat", "POST", payload);
        } else {
          const stream = await fetch("/api/genie/chat/stream", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
            signal: controller.current.signal,
          });
          if (!stream.ok || !stream.body)
            throw Error(
              stream.status === 401
                ? "Please sign in."
                : "Connection interrupted. Retry this message to recover the result.",
            );
          await readEvents(stream.body, ({ event, data }) => {
            const t = data as {
              tool: string;
              text: string;
              duration_ms: number;
              message: string;
              result: string;
              arguments: string[];
            };

            if (event === "thinking_started")
              P(["Understanding your request…"]);
            if (event.startsWith("tool_"))
              P((old) => [
                ...old,
                (labels[t.tool] || t.tool.replaceAll("_", " ")) +
                  " · " +
                  (event === "tool_started"
                    ? "Running"
                    : event === "tool_failed"
                      ? "Failed"
                      : "Completed") +
                  " " +
                  (t.duration_ms !== undefined
                    ? Math.round(t.duration_ms) + " ms"
                    : ""),
              ]);
            if (event === "text_delta") D(t.text);
            if (event === "recommendations") F(data as Dish[]);
            if (event === "cart_updated") C(data as Cart);
            if (event === "error") throw Error(t.message);
            if (event === "completed") r = data as Reply;
          });
        }
      } finally {
        controller.current = null;
        P([]);
        D("");
        F([]);
      }
      if (!r)
        throw Error(
          "Connection interrupted. Retry this message to recover the result.",
        );
      setRetry(null);
      Id(r.conversation_id);
      S((m) => [...m, { role: "assistant", content: r!.message, reply: r }]);
      await Promise.all([sync(), api<Conv[]>("conversations").then(L)]);
    });
  }
  function mutate(path: string, method: string, body?: unknown) {
    void run(async () => {
      try {
        await api(path, method, body);
      } finally {
        await sync();
      }
      S((m) =>
        m.map((x) => ({
          ...x,
          reply: x.reply
            ? { ...x.reply, pending_action: undefined }
            : undefined,
        })),
      );
    });
  }
  function add(d: Dish) {
    mutate("cart/items", "POST", {
      dish_id: d.dish_id,
      quantity: 1,
      expected_version: cart?.version,
    });
  }
  function fresh() {
    Id(null);
    S([]);
    I("");
    setRetry(null);
    V("Genie");
    Nav(false);
    N("");
  }
  if (profile === undefined)
    return (
      <main className="boot">
        <Brand />
        <p>{notice || "Opening your workspace…"}</p>
        {notice && <button onClick={init}>Retry</button>}
      </main>
    );
  if (!profile) return <Login done={init} />;
  return (
    <main
      className={
        "workspace " +
        (compact ? "compact " : "") +
        (nav ? "nav-open " : "") +
        (sheet ? "cart-open" : "")
      }
    >
      <aside className="sidebar">
        <Brand />
        <button className="primary" disabled={busy} onClick={fresh}>
          <Plus /> New chat
        </button>
        {[
          ["Genie", MessageCircle],
          ["Explore food", Compass],
          ["Group order", ShoppingBag],
          ["My orders", Receipt],
          ["Profile", UserRound],
        ].map(([name, Icon]) => {
          const Label = Icon as typeof Compass;
          return (
            <button
              key={String(name)}
              className={view === name ? "current" : ""}
              disabled={busy}
              onClick={() => {
                V(String(name));
                Nav(false);
              }}
            >
              <Label />
              {String(name)}
            </button>
          );
        })}
        <h4>CONVERSATIONS</h4>
        {list.map((c) => (
          <div className="conv" key={c.conversation_id}>
            <button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  const m = await api<Message[]>(
                    "conversations/" + c.conversation_id + "/messages",
                  );
                  fresh();
                  Id(c.conversation_id);
                  S(m);
                })
              }
            >
              Chat · {new Date(c.created_at).toLocaleDateString("en-IN")}
            </button>
            <button
              aria-label="Delete conversation"
              disabled={busy}
              onClick={() => {
                if (confirm("Delete this conversation?"))
                  void run(async () => {
                    await api("conversations/" + c.conversation_id, "DELETE");
                    L(list.filter((x) => x !== c));
                    if (cid === c.conversation_id) fresh();
                  });
              }}
            >
              <Trash2 size={14} />
            </button>
          </div>
        ))}
        <button
          className="logout"
          disabled={busy}
          onClick={() =>
            run(async () => {
              await api("auth/logout", "POST");
              location.reload();
            })
          }
        >
          <LogOut /> Sign out
        </button>
      </aside>
      <div className="middle">
        <header>
          <button
            aria-label="Toggle navigation"
            onClick={() => {
              Nav(!nav);
              Compact(!compact);
            }}
          >
            <Menu />
          </button>
          <MapPin size={17} />
          {profile.city || "Delivery location"}{" "}
          {profile.diet && (
            <small className="dietIndicator">
              {
                (
                  {
                    veg: "Vegetarian",
                    nonveg: "Non-vegetarian",
                    jain: "Jain",
                    eggetarian: "Eggetarian",
                  } as Record<string, string>
                )[profile.diet]
              }
            </small>
          )}
          <button className="cartToggle" onClick={() => Sheet(!sheet)}>
            <ShoppingBag />
            {cart?.items.length || 0}
          </button>
        </header>
        {notice && (
          <div role="alert" className="notice">
            {notice}{" "}
            {retry && (
              <button onClick={() => chat(retry!.text)}>Retry message</button>
            )}
          </div>
        )}
        <div className="scroll">
          {view === "Profile" ? (
            <Settings
              profile={profile}
              done={async () => {
                await init();
                fresh();
                V("Profile");
              }}
            />
          ) : view === "Group order" ? (
            <GroupOrdering transferred={() => { V("Genie"); Sheet(true); void sync().catch(() => N("Cart refresh failed.")); }} />
          ) : view === "Explore food" ? (
            <Explore add={add} />
          ) : view === "My orders" ? (
            <Orders />
          ) : (
            <>
              {!messages.length && (
                <div className="welcome">
                  <Illustration large />
                  <small>
                    Good{" "}
                    {new Date().getHours() < 12
                      ? "morning"
                      : new Date().getHours() < 18
                        ? "afternoon"
                        : "evening"}
                    {profile.display_name ? ", " + profile.display_name : ""}
                  </small>
                  <h1>
                    What are you
                    <br />
                    craving today?
                  </h1>
                  <div className="prompts">
                    <button
                      disabled={busy}
                      onClick={() => chat("Find food for this time of day")}
                    >
                      Find food for this time of day
                    </button>
                    {hasHistory && (
                      <button
                        disabled={busy}
                        onClick={() =>
                          chat(
                            "Recommend something based on my previous orders",
                          )
                        }
                      >
                        Based on past orders
                      </button>
                    )}
                  </div>
                  <label>
                    Playback language{" "}
                    <select
                      value={voiceLang}
                      onChange={(e) => VL(e.target.value)}
                    >
                      <option value="en-IN">English</option>
                      <option value="hi-IN">Hindi</option>
                    </select>
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={autoVoice}
                      onChange={(e) => AV(e.target.checked)}
                    />{" "}
                    Read new replies aloud
                  </label>
                  <div className="prompts">
                    {[
                      "Something spicy under ₹" +
                        Number(profile.default_budget || 300),
                      "Find vegetarian meals nearby",
                      "Quick bites in 20 minutes",
                    ].map((x) => (
                      <button disabled={busy} key={x} onClick={() => chat(x)}>
                        {x} ↗
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {messages.map((m, index) => {
                const r = m.reply;
                return (
                  <article key={index} className={"message " + m.role}>
                    <small>{m.role === "user" ? "You" : "Genie"}</small>
                    <p>{m.content}</p>
                    {m.role === "assistant" && (
                      <Speak
                        message={m.content}
                        language={voiceLang}
                        automatic={autoVoice && index === messages.length - 1}
                      />
                    )}
                    {r?.recommendations?.slice(0, 3).map((d) => (
                      <Food key={d.dish_id} dish={d} add={() => add(d)} />
                    ))}
                    {r?.order_preview && (
                      <div className="receipt">
                        <h3>Review your order</h3>
                        <p>{r.order_preview.restaurant?.name}</p>
                        {r.order_preview.destination_city && (
                          <p>
                            Deliver to {r.order_preview.destination_label} ·{" "}
                            {r.order_preview.destination_city}
                          </p>
                        )}
                        {r.order_preview.estimated_delivery_minutes && (
                          <p>
                            Estimated delivery in{" "}
                            {r.order_preview.estimated_delivery_minutes} minutes
                          </p>
                        )}
                        {r.order_preview.items.map((i) => (
                          <p key={i.item_id}>
                            {i.quantity} × {i.dish_name} · {money(i.line_total)}
                          </p>
                        ))}
                        <p>
                          Subtotal {money(r.order_preview.subtotal)} · Delivery{" "}
                          {money(r.order_preview.delivery_fee)}
                        </p>
                        <strong className="checkoutTotal">Total <span>{money(r.order_preview.total)}</span></strong>
                        <p>
                          Expires{" "}
                          {new Date(
                            r.order_preview.expires_at,
                          ).toLocaleTimeString("en-IN")}
                        </p>
                      </div>
                    )}
                    {r?.pending_action && index === messages.length - 1 && (
                      <div>
                        <button
                          disabled={busy}
                          className="primary"
                          onClick={() => {
                            if (
                              r.pending_action !==
                                "AWAITING_HIGH_VALUE_CONFIRMATION" ||
                              confirm(r.message)
                            )
                              chat("Yes");
                          }}
                        >
                          Confirm simulated order
                        </button>
                        <button disabled={busy} onClick={() => chat("No")}>
                          Cancel
                        </button>
                        <button onClick={() => Sheet(true)}>Edit cart</button>
                      </div>
                    )}
                    {r?.response_type === "ORDER_PLACED" && r.order_status && (
                      <Tracking initial={r.order_status} />
                    )}
                    {r?.response_type === "ORDER_PLACED" && (
                      <button onClick={() => V("My orders")}>
                        Track order
                      </button>
                    )}
                    {!!r?.tool_trace.length && (
                      <details>
                        <summary>How Genie helped</summary>
                        {r.tool_trace.map((t, n) => (
                          <p key={n}>
                            {t.tool.replaceAll("_", " ")} ·{" "}
                            {t.success ? "Completed" : "Failed"} ·{" "}
                            {Math.round(t.duration_ms)} ms
                          </p>
                        ))}
                      </details>
                    )}
                  </article>
                );
              })}
              {busy && (
                <section aria-live="polite">
                  <p>{progress.at(-1) || "Working on your request…"}</p>
                  <details>
                    <summary>Live execution</summary>
                    {progress.map((s, i) => (
                      <p key={i}>{s}</p>
                    ))}
                  </details>
                  {draft}
                  {picks.map((d) => (
                    <p key={d.dish_id}>
                      {d.dish_name} · {money(d.price)}
                    </p>
                  ))}
                  <button onClick={() => controller.current?.abort()}>
                    Stop viewing response
                  </button>
                </section>
              )}
              <div ref={bottom} />
            </>
          )}
        </div>
        {view === "Genie" && (
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault();
              chat(input);
            }}
          >
            <VoiceInput transcript={I} disabled={busy} />
            <textarea
              aria-label="Message Genie"
              placeholder="Ask Genie for a meal…"
              value={input}
              rows={1}
              onChange={(e) => I(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  chat(input);
                }
              }}
            />
            <button
              className="primary"
              aria-label="Send message"
              disabled={busy || !input.trim()}
            >
              <Send />
            </button>
          </form>
        )}
      </div>
      <aside className="basket">
        <div className="row">
          <h2>Your cart</h2>
          <button
            aria-label="Close cart"
            onClick={() => Sheet(false)}
            className="close"
          >
            <X />
          </button>
        </div>
        <small>SIMULATED ORDERING</small>
        {!cart?.items.length ? (
          <div className="empty">
            <span className="emptyBag"><ShoppingBag size={34} /></span>
            <h3>Your cart is empty</h3>
            <p>Add a dish to start your order.</p>
          </div>
        ) : (
          <>
            <h3>{cart.restaurant?.name}</h3>
            {cart.items.map((line) => (
              <div className="line" key={line.item_id}>
                <strong>{line.dish_name}</strong>
                <span>{money(line.line_total)}</span>
                <div>
                  {[-1, 1].map((n) => (
                    <button
                      key={n}
                      aria-label={
                        n < 0 ? "Decrease quantity" : "Increase quantity"
                      }
                      disabled={busy || line.quantity + n < 1}
                      onClick={() =>
                        mutate("cart/items/" + line.item_id, "PATCH", {
                          expected_version: cart.version,
                          quantity: line.quantity + n,
                        })
                      }
                    >
                      {n < 0 ? "−" : "+"}
                    </button>
                  ))}{" "}
                  × {line.quantity}
                </div>
                <button
                  disabled={busy}
                  aria-label="Remove dish"
                  onClick={() =>
                    mutate(
                      "cart/items/" +
                        line.item_id +
                        "?expected_version=" +
                        cart.version,
                      "DELETE",
                    )
                  }
                >
                  <Trash2 size={15} />
                </button>
              </div>
            ))}
            <p>Subtotal {money(cart.subtotal)}</p>
            <p>Delivery {money(cart.delivery_fee)}</p>
            <h3>Total {money(cart.total)}</h3>
            {cart.active_budget && (
              <>
                <progress
                  value={Number(cart.total)}
                  max={Number(cart.active_budget)}
                />
                <p>{money(cart.remaining_budget || 0)} budget remaining</p>
              </>
            )}
            {cart.estimated_delivery_minutes && (
              <p>Estimated {cart.estimated_delivery_minutes} min</p>
            )}
            {cart.validation_issues.map((i) => (
              <p key={i.message}>{i.message}</p>
            ))}
            <button
              className="primary"
              disabled={busy || !cart.eligible_for_checkout}
              onClick={() => chat("Proceed to checkout")}
            >
              Review order
            </button>
            <button
              disabled={busy}
              onClick={() => {
                if (confirm("Clear your cart?"))
                  mutate("cart?expected_version=" + cart.version, "DELETE");
              }}
            >
              Clear cart
            </button>
          </>
        )}
      </aside>
    </main>
  );
}
