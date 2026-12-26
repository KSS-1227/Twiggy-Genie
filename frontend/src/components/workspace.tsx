"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Clock3,
  Compass,
  Loader2,
  LogOut,
  MapPin,
  Menu,
  MessageCircle,
  Plus,
  Receipt,
  Send,
  ShieldAlert,
  ShoppingBag,
  Sparkles,
  Square,
  Trash2,
  UserRound,
  Wrench,
  XCircle,
} from "lucide-react";
import { api, Cart, Dish, Order, Profile, Reply, money } from "../lib/commerce";
import { readEvents, labels } from "../lib/events";
import { Login, Settings } from "./account";
import { Explore, Orders } from "./browse";
import { CartPanel } from "./cart-panel";
import { Brand, Food } from "./food";
import { GroupOrdering } from "./group";
import { Tracking } from "./tracking";
import { Speak, VoiceInput } from "./voice";
import { WelcomeHome } from "./welcome-home";

type Message = { role: string; content: string; reply?: Reply };
type Conv = { conversation_id: string; created_at: string };
type ToolEvent = { label: string; status: "running" | "done" | "failed"; ms?: number };

export default function Workspace() {
  const [profile, ProfileState] = useState<Profile | null | undefined>(undefined);
  const [view, V] = useState("Genie");
  const [cart, C] = useState<Cart | null>(null);
  const [list, L] = useState<Conv[]>([]);
  const [cid, Id] = useState<string | null>(null);
  const [messages, S] = useState<Message[]>([]);
  const [input, I] = useState("");
  const [busy, B] = useState(false);
  const [notice, N] = useState("");
  const [nav, Nav] = useState(false);
  const [sheet, Sheet] = useState(false);
  const [compact, Compact] = useState(false);
  const [exploreSeed, setExploreSeed] = useState<{
    query?: string;
    cuisine?: string;
    key: number;
  }>({ key: 0 });

  const controller = useRef<AbortController | null>(null);
  const [progress, P] = useState<string[]>([]);
  const [toolEvents, setToolEvents] = useState<ToolEvent[]>([]);
  const [draft, D] = useState("");
  const [picks, F] = useState<Dish[]>([]);
  const [recentOrders, setRecentOrders] = useState<Order[]>([]);

  useEffect(() => {
    const showInvitation = () => {
      if (new URLSearchParams(location.hash.slice(1)).has("group-invite")) {
        V("Group order");
        Nav(false);
        Sheet(false);
      }
    };
    const t = setTimeout(() => {
      if (sessionStorage.getItem("twiggy-group-view")) V("Group order");
      showInvitation();
    }, 0);
    window.addEventListener("hashchange", showInvitation);
    return () => {
      clearTimeout(t);
      window.removeEventListener("hashchange", showInvitation);
      controller.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (view === "Group order") sessionStorage.setItem("twiggy-group-view", "1");
    else if (profile) sessionStorage.removeItem("twiggy-group-view");
  }, [view, profile]);

  const [voiceLang, VL] = useState("en-IN");
  const [autoVoice, AV] = useState(false);
  const lock = useRef(false);
  const bottom = useRef<HTMLDivElement>(null);
  const [retry, setRetry] = useState<{ id: string; text: string } | null>(null);
  const cartRev = useRef(0);

  const sync = useCallback(async () => {
    const seq = ++cartRev.current;
    const data = await api<Cart>("cart");
    if (seq === cartRev.current) C(data);
  }, []);

  function selectConversation(id: string | null) {
    Id(id);
    if (id) sessionStorage.setItem("twiggy-active-conversation", id);
    else sessionStorage.removeItem("twiggy-active-conversation");
  }

  const init = useCallback(async () => {
    try {
      const p = await api<Profile>("profile");
      ProfileState(p);
      void api<{ items: Order[] }>("orders?page_size=5")
        .then((history) => setRecentOrders(history.items))
        .catch(() => setRecentOrders([]));
      if (!p.city) V("Profile");
      const [, conversations] = await Promise.all([sync(), api<Conv[]>("conversations")]);
      L(conversations);
      const saved = sessionStorage.getItem("twiggy-active-conversation");
      if (saved && conversations.some(c => c.conversation_id === saved)) {
        const messages = await api<Message[]>("conversations/" + saved + "/messages");
        Id(saved);
        S(messages);
      }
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
  }, [messages, busy, draft]);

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
      setToolEvents([]);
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
            if (event.startsWith("tool_")) {
              const label = labels[t.tool] || t.tool.replaceAll("_", " ");
              const statusText =
                event === "tool_started"
                  ? "Running"
                  : event === "tool_failed"
                    ? "Failed"
                    : "Completed";
              P((old) => [
                ...old,
                label +
                  " · " +
                  statusText +
                  " " +
                  (t.duration_ms !== undefined
                    ? Math.round(t.duration_ms) + " ms"
                    : ""),
              ]);
              setToolEvents((old) => [
                ...old,
                {
                  label,
                  status:
                    event === "tool_started"
                      ? "running"
                      : event === "tool_failed"
                        ? "failed"
                        : "done",
                  ms:
                    t.duration_ms !== undefined
                      ? Math.round(t.duration_ms)
                      : undefined,
                },
              ]);
            }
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
        setToolEvents([]);
        D("");
        F([]);
      }
      if (!r)
        throw Error(
          "Connection interrupted. Retry this message to recover the result.",
        );
      setRetry(null);
      selectConversation(r.conversation_id);
      S((m) => [...m, { role: "assistant", content: r!.message, reply: r }]);
      await Promise.all([sync(), api<Conv[]>("conversations").then(L)]);
    });
  }

  function mutate(path: string, method: string, body?: unknown, addedDish?: Dish) {
    void run(async () => {
      try {
        const updated = await api<Cart>(path, method, body);
        if (addedDish && updated.estimated_delivery_minutes != null &&
            updated.estimated_delivery_minutes !== addedDish.eta_minutes) {
          N(`Added to cart. The current estimate for your cart is ${updated.estimated_delivery_minutes} minutes.`);
        }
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
    }, d);
  }

  function fresh() {
    selectConversation(null);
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
        <p className="text-sm font-medium text-[#6c625b]">
          {notice || "Opening your workspace…"}
        </p>
        {notice && (
          <button type="button" onClick={init} className="primary">
            Retry
          </button>
        )}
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
      <div
        className="drawerBackdrop"
        aria-hidden="true"
        onClick={() => {
          Nav(false);
          Sheet(false);
        }}
      />

      <aside className="sidebar" aria-label="Primary navigation">
        <div className="mb-4 flex items-center justify-between px-1">
          <Brand />
        </div>

        <button
          type="button"
          className="primary mb-3 w-full"
          disabled={busy}
          onClick={fresh}
        >
          <Plus size={16} /> New chat
        </button>

        <nav className="flex flex-col gap-1">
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
                type="button"
                key={String(name)}
                className={`navItem ${view === name ? "current" : ""}`}
                disabled={busy}
                onClick={() => {
                  V(String(name));
                  Nav(false);
                }}
              >
                <Label size={17} />
                <span>{String(name)}</span>
              </button>
            );
          })}
        </nav>

        <div className="mt-6 flex-1 space-y-1">
          <h4 className="px-3 text-[10px] font-bold uppercase tracking-widest text-[#857a72]">
            CONVERSATIONS
          </h4>
          {!list.length ? (
            <p className="px-3 py-1 text-xs text-[#8e8279]">No past chats yet</p>
          ) : (
            list.map((c) => (
              <div
                className={`flex items-center justify-between gap-1 rounded-xl px-1 ${
                  cid === c.conversation_id ? "bg-[#faf6f0]" : ""
                }`}
                key={c.conversation_id}
              >
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const m = await api<Message[]>(
                        "conversations/" + c.conversation_id + "/messages",
                      );
                      fresh();
                      selectConversation(c.conversation_id);
                      S(m);
                    })
                  }
                  className="min-h-[36px] flex-1 justify-start truncate px-2 py-1.5 text-left text-xs font-medium text-[#4a423d] hover:bg-[#f5efe6]"
                >
                  Chat · {new Date(c.created_at).toLocaleDateString("en-IN")}
                </button>
                <button
                  type="button"
                  aria-label="Delete conversation"
                  disabled={busy}
                  onClick={() => {
                    if (confirm("Delete this conversation?"))
                      void run(async () => {
                        await api(
                          "conversations/" + c.conversation_id,
                          "DELETE",
                        );
                        L(list.filter((x) => x !== c));
                        if (cid === c.conversation_id) fresh();
                      });
                  }}
                  className="min-h-[32px] p-1.5 text-[#857a72] hover:bg-[#fef2f2] hover:text-[#b91c1c]"
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))
          )}
        </div>

        <div className="mt-auto border-t border-[#efe7dc] pt-3">
          {profile.display_name && (
            <div className="mb-2 flex items-center gap-2.5 rounded-xl bg-[#faf6f0] px-3 py-2">
              <span className="inline-grid h-8 w-8 shrink-0 place-items-center rounded-full bg-[#c94210] text-xs font-bold text-white">
                {profile.display_name.slice(0, 1).toUpperCase()}
              </span>
              <div className="min-w-0">
                <p className="truncate text-xs font-bold text-[#1e1916]">
                  {profile.display_name}
                </p>
                <p className="truncate text-[11px] text-[#756a62]">
                  {profile.city || "Set location"}
                </p>
              </div>
            </div>
          )}
          <button
            type="button"
            className="navItem w-full text-[#5b514a]"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api("auth/logout", "POST");
                location.reload();
              })
            }
          >
            <LogOut size={16} /> Sign out
          </button>
        </div>
      </aside>

      <div className="middle">
        <header>
          <button
            type="button"
            aria-label="Toggle navigation"
            onClick={() => {
              Nav(!nav);
              Compact(!compact);
            }}
            className="min-h-[38px] border border-[#e7ddd0] bg-white p-2 text-[#3f3732] hover:bg-[#f5efe6]"
          >
            <Menu size={18} />
          </button>

          <div className="flex min-w-0 items-center gap-2">
            <span className="inline-flex items-center gap-1.5 truncate rounded-full border border-[#e7ddd0] bg-white px-3 py-1 text-xs font-semibold text-[#1e1916]">
              <MapPin size={14} className="shrink-0 text-[#c94210]" />
              <span className="truncate">
                {profile.city || "Delivery location"}
              </span>
            </span>

            {profile.diet && (
              <small className="dietIndicator hidden rounded-full bg-[#fdf0e8] px-2.5 py-1 text-xs font-semibold text-[#9e3009] sm:inline-flex">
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
          </div>

          <button
            type="button"
            className="cartToggle min-h-[38px] border border-[#f2cab6] bg-[#fdf0e8] px-3 text-xs font-bold text-[#9e3009]"
            onClick={() => Sheet(!sheet)}
          >
            <ShoppingBag size={16} />
            <span className="tabular">{cart?.items.length || 0}</span>
            {cart && cart.items.length > 0 && (
              <span className="tabular hidden xs:inline">
                · {money(cart.total)}
              </span>
            )}
          </button>
        </header>

        {notice && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 border-b border-[#f5d0a9] bg-[#fff4e5] px-4 py-2.5 text-sm font-medium text-[#8a3b18]"
          >
            <span>{notice}</span>
            {retry && (
              <button
                type="button"
                onClick={() => chat(retry!.text)}
                className="min-h-[32px] border border-[#e9b885] bg-white px-3 py-1 text-xs font-bold text-[#8a3b18]"
              >
                Retry message
              </button>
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
                V(new URLSearchParams(location.hash.slice(1)).has("group-invite")
                  ? "Group order"
                  : "Profile");
              }}
            />
          ) : view === "Group order" ? (
            <GroupOrdering
              transferred={sync}
              checkout={() => {
                V("Genie");
                Sheet(true);
                void sync().catch(() => N("Cart refresh failed."));
              }}
            />
          ) : view === "Explore food" ? (
            <Explore
              key={exploreSeed.key}
              add={add}
              initialQuery={exploreSeed.query}
              initialCuisine={exploreSeed.cuisine}
            />
          ) : view === "My orders" ? (
            <Orders />
          ) : (
            <>
              {!messages.length && (
                <WelcomeHome
                  profile={profile}
                  recentOrders={recentOrders}
                  busy={busy}
                  onChat={chat}
                  onExplore={(query, cuisine) => {
                    setExploreSeed((s) => ({
                      query,
                      cuisine,
                      key: s.key + 1,
                    }));
                    V("Explore food");
                  }}
                  onProfile={() => V("Profile")}
                  voiceLang={voiceLang}
                  setVoiceLang={VL}
                  autoVoice={autoVoice}
                  setAutoVoice={AV}
                />
              )}

              {messages.map((m, index) => {
                const r = m.reply;
                const isUser = m.role === "user";
                return (
                  <article
                    key={index}
                    className={"message " + m.role}
                  >
                    {isUser ? (
                      <div className="rounded-2xl rounded-tr-sm bg-[#231d19] px-4 py-3 text-sm text-[#fff9f2] shadow-sm">
                        <small className="mb-1 block text-[10px] font-bold uppercase tracking-wider text-[#d9c3b3]">
                          You
                        </small>
                        <p className="whitespace-pre-wrap leading-relaxed">
                          {m.content}
                        </p>
                      </div>
                    ) : (
                      <div className="space-y-3 rounded-2xl border border-[#e7ddd0] bg-white p-4 shadow-[var(--shadow-sm)] sm:p-5">
                        <div className="flex items-center gap-2">
                          <span className="inline-grid h-7 w-7 place-items-center rounded-lg bg-[#fdf0e8] text-[#c94210]">
                            <Sparkles size={15} />
                          </span>
                          <small className="text-xs font-extrabold uppercase tracking-wider text-[#c94210]">
                            Genie
                          </small>
                        </div>

                        <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-[#251f1c]">
                          {m.content}
                        </p>

                        <Speak
                          message={m.content}
                          language={voiceLang}
                          automatic={autoVoice && index === messages.length - 1}
                        />

                        {!!r?.recommendations?.length && (
                          <div className="grid grid-cols-1 gap-3.5 pt-2 md:grid-cols-2">
                            {r.recommendations.slice(0, 3).map((d, dishIdx, arr) => (
                              <Food
                                key={d.dish_id}
                                dish={d}
                                add={() => add(d)}
                                disabled={busy}
                                featured={arr.length % 2 === 1 && dishIdx === 0}
                              />
                            ))}
                          </div>
                        )}

                        {r?.order_preview && (
                          <div className="rounded-2xl border border-[#f2cab6] bg-[#fcf8f3] p-4 space-y-3">
                            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#efe3d5] pb-3">
                              <div>
                                <span className="text-[11px] font-bold uppercase tracking-wider text-[#c94210]">
                                  Order preview
                                </span>
                                <h3 className="text-lg font-extrabold text-[#1e1916]">
                                  Review your order
                                </h3>
                                <p className="text-sm font-semibold text-[#4a423d]">
                                  {r.order_preview.restaurant?.name}
                                </p>
                              </div>
                              {r.order_preview.estimated_delivery_minutes && (
                                <span className="tabular inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-xs font-bold text-[#3f3732] ring-1 ring-[#e7ddd0]">
                                  <Clock3
                                    size={13}
                                    className="text-[#c94210]"
                                  />
                                  Estimated delivery in{" "}
                                  {r.order_preview.estimated_delivery_minutes}{" "}
                                  minutes
                                </span>
                              )}
                            </div>

                            {r.order_preview.destination_city && (
                              <p className="inline-flex items-center gap-1.5 text-xs font-medium text-[#5b514a]">
                                <MapPin size={13} className="text-[#c94210]" />
                                Deliver to {r.order_preview.destination_label} ·{" "}
                                {r.order_preview.destination_city}
                              </p>
                            )}

                            <div className="divide-y divide-[#efe3d5] rounded-xl bg-white px-3 py-1 ring-1 ring-[#efe3d5]">
                              {r.order_preview.items.map((i) => (
                                <div
                                  key={i.item_id}
                                  className="flex items-center justify-between py-2 text-sm"
                                >
                                  <span className="font-medium text-[#1e1916]">
                                    {i.quantity} × {i.dish_name}
                                    {i.allocations?.map(a => <small className="block" key={a.participant}>{a.participant} · {a.diet} × {a.quantity}</small>)}
                                  </span>
                                  <span className="tabular font-bold text-[#1e1916]">
                                    {money(i.line_total)}
                                  </span>
                                </div>
                              ))}
                            </div>

                            <div className="space-y-1 text-xs text-[#5b514a]">
                              <div className="flex justify-between">
                                <span>Subtotal</span>
                                <span className="tabular font-semibold">
                                  {money(r.order_preview.subtotal)}
                                </span>
                              </div>
                              <div className="flex justify-between">
                                <span>Delivery</span>
                                <span className="tabular font-semibold">
                                  {money(r.order_preview.delivery_fee)}
                                </span>
                              </div>
                              <div className="flex justify-between border-t border-[#efe3d5] pt-2 text-base font-extrabold text-[#1e1916]">
                                <span>Total</span>
                                <span className="tabular text-[#c94210]">
                                  {money(r.order_preview.total)}
                                </span>
                              </div>
                            </div>

                            <p className="tabular text-[11px] text-[#756a62]">
                              Expires{" "}
                              {new Date(
                                r.order_preview.expires_at,
                              ).toLocaleTimeString("en-IN")}
                            </p>
                          </div>
                        )}

                        {r?.pending_action && index === messages.length - 1 && (
                          <div className="space-y-2.5 pt-1">
                            {r.pending_action ===
                              "AWAITING_HIGH_VALUE_CONFIRMATION" && (
                              <div className="flex items-start gap-2 rounded-xl border border-[#f5c2c7] bg-[#fef2f2] p-3 text-xs font-semibold text-[#991b1b]">
                                <ShieldAlert
                                  size={15}
                                  className="mt-0.5 shrink-0"
                                />
                                <span>
                                  High-value safeguard: Orders above ₹2,000
                                  require explicit second confirmation before
                                  placement.
                                </span>
                              </div>
                            )}
                            <div className="flex flex-wrap gap-2">
                              <button
                                type="button"
                                disabled={busy}
                                className="primary px-5"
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
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => chat("No")}
                                className="border border-[#e7ddd0] bg-[#faf6f0] px-4 text-[#3f3732]"
                              >
                                Cancel
                              </button>
                              <button
                                type="button"
                                onClick={() => Sheet(true)}
                                className="border border-[#e7ddd0] bg-white px-4 text-[#3f3732]"
                              >
                                Edit cart
                              </button>
                            </div>
                          </div>
                        )}

                        {r?.response_type === "ORDER_PLACED" &&
                          r.order_status && <Tracking initial={r.order_status} />}

                        {r?.response_type === "ORDER_PLACED" && (
                          <button
                            type="button"
                            onClick={() => V("My orders")}
                            className="border border-[#f2cab6] bg-[#fdf0e8] px-4 text-xs font-bold text-[#9e3009]"
                          >
                            Track order
                          </button>
                        )}

                        {!!r?.tool_trace.length && (
                          <details className="rounded-xl border border-[#efe7dc] bg-[#fcf9f4] px-3.5 py-2 text-xs">
                            <summary className="flex items-center gap-1.5 font-semibold text-[#5b514a]">
                              <Wrench size={12} className="text-[#c94210]" />
                              How Genie helped ({r.tool_trace.length} tool
                              {r.tool_trace.length > 1 ? "s" : ""})
                            </summary>
                            <div className="mt-2 space-y-1.5 border-t border-[#efe7dc] pt-2">
                              {r.tool_trace.map((t, n) => (
                                <div
                                  key={n}
                                  className="flex items-center justify-between gap-2 text-[#4a423d]"
                                >
                                  <span className="inline-flex items-center gap-1.5 font-medium capitalize">
                                    {t.success ? (
                                      <CheckCircle2
                                        size={13}
                                        className="text-[#15803d]"
                                      />
                                    ) : (
                                      <XCircle
                                        size={13}
                                        className="text-[#b91c1c]"
                                      />
                                    )}
                                    {t.tool.replaceAll("_", " ")}
                                  </span>
                                  <span className="tabular text-[#756a62]">
                                    {t.success ? "Completed" : "Failed"} ·{" "}
                                    {Math.round(t.duration_ms)} ms
                                  </span>
                                </div>
                              ))}
                            </div>
                          </details>
                        )}
                      </div>
                    )}
                  </article>
                );
              })}

              {busy && (
                <section
                  aria-live="polite"
                  className="mx-auto my-4 max-w-[820px] space-y-3 rounded-2xl border border-[#f2cab6] bg-white p-4 shadow-[var(--shadow-sm)] sm:p-5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <Loader2
                        size={17}
                        className="animate-spin text-[#c94210]"
                      />
                      <p className="text-sm font-bold text-[#1e1916]">
                        {progress.at(-1) || "Working on your request…"}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => controller.current?.abort()}
                      className="min-h-[32px] border border-[#e7ddd0] bg-[#faf6f0] px-3 py-1 text-xs font-semibold text-[#5b514a]"
                    >
                      <Square size={11} className="fill-current" /> Stop viewing
                      response
                    </button>
                  </div>

                  {toolEvents.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {toolEvents.map((ev, idx) => (
                        <span
                          key={idx}
                          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${
                            ev.status === "failed"
                              ? "bg-[#fef2f2] text-[#b91c1c]"
                              : ev.status === "done"
                                ? "bg-[#ecfdf5] text-[#15803d]"
                                : "bg-[#fdf0e8] text-[#c94210]"
                          }`}
                        >
                          {ev.status === "running" && (
                            <Loader2 size={11} className="animate-spin" />
                          )}
                          {ev.status === "done" && <CheckCircle2 size={11} />}
                          {ev.status === "failed" && <XCircle size={11} />}
                          {ev.label}
                          {ev.ms !== undefined && (
                            <span className="tabular opacity-75">
                              {ev.ms} ms
                            </span>
                          )}
                        </span>
                      ))}
                    </div>
                  )}

                  <details className="text-xs text-[#6c625b]">
                    <summary className="font-semibold">Live execution</summary>
                    <div className="mt-1.5 space-y-1">
                      {progress.map((s, i) => (
                        <p key={i}>{s}</p>
                      ))}
                    </div>
                  </details>

                  {draft && (
                    <p className="whitespace-pre-wrap text-sm leading-relaxed text-[#251f1c]">
                      {draft}
                    </p>
                  )}

                  {picks.length > 0 && (
                    <div className="flex flex-wrap gap-2 pt-1">
                      {picks.map((d) => (
                        <span
                          key={d.dish_id}
                          className="rounded-xl border border-[#e7ddd0] bg-[#faf6f0] px-3 py-1.5 text-xs font-semibold text-[#1e1916]"
                        >
                          {d.dish_name} ·{" "}
                          <span className="tabular text-[#c94210]">
                            {money(d.price)}
                          </span>
                        </span>
                      ))}
                    </div>
                  )}
                </section>
              )}

              <div ref={bottom} />
            </>
          )}
        </div>

        {view === "Genie" && (
          <div className="composerWrap">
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
                placeholder="Ask Genie for biryani, spicy curries under ₹400…"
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
                className="primary min-h-[40px] px-3.5"
                aria-label="Send message"
                disabled={busy || !input.trim()}
              >
                <Send size={16} />
              </button>
            </form>
          </div>
        )}
      </div>

      <CartPanel
        cart={cart}
        busy={busy}
        onClose={() => Sheet(false)}
        onUpdateQty={(itemId, quantity) =>
          mutate("cart/items/" + itemId, "PATCH", {
            expected_version: cart?.version,
            quantity,
          })
        }
        onRemove={(itemId) =>
          mutate(
            "cart/items/" + itemId + "?expected_version=" + cart?.version,
            "DELETE",
          )
        }
        onCheckout={() => chat("Proceed to checkout")}
        onClear={() => {
          if (cart && confirm("Clear your cart?"))
            mutate("cart?expected_version=" + cart.version, "DELETE");
        }}
      />
    </main>
  );
}
