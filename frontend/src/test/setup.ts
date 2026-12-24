import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

import { AxiosError } from "axios";

import { fetchCurrentUser, login, logout, register } from "@/api/auth";
import { http } from "@/api/client";
import { fetchHealth } from "@/api/health";
import { clone, fixtures } from "@/test/fixtures";

// No real HTTP request ever leaves a unit test: an unmocked call behaves like an unreachable API.
http.defaults.adapter = (config) => Promise.reject(new AxiosError("Network Error", "ERR_NETWORK", config));

// No network in unit tests: GET /health is mocked (unreachable by default, as without a backend).
vi.mock("@/api/health", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/health")>()),
  fetchHealth: vi.fn(),
}));

// Accounts: by default a session exists (the real GET /api/auth/me answer), so the private pages
// render as for a connected merchant. Auth tests override it (no session, pending, errors).
vi.mock("@/api/auth", () => ({ fetchCurrentUser: vi.fn(), login: vi.fn(), register: vi.fn(), logout: vi.fn() }));

// The private pages are lazy routes: their first load (module transform) can take more than the
// default 1 s of findBy/waitFor on a slower machine (Windows, parallel workers). Waits still end as
// soon as the element appears; only the upper bound changes.
configure({ asyncUtilTimeout: 5_000 });

beforeEach(() => {
  // Full reset first: a one-time answer (mockRejectedValueOnce…) left unused by a test that failed or
  // timed out must never leak into the next test, whatever the order of the tests.
  for (const mock of [fetchHealth, fetchCurrentUser, login, register, logout]) vi.mocked(mock).mockReset();
  vi.mocked(fetchHealth).mockRejectedValue(new Error("offline"));
  vi.mocked(fetchCurrentUser).mockResolvedValue(clone(fixtures.auth.me).user!);
});

// jsdom lacks these browser APIs used by Motion, Radix and the theme.
let reducedMotion = false;
export function setReducedMotion(value: boolean) {
  reducedMotion = value;
}

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn((query: string) => ({
    matches: query.includes("prefers-reduced-motion") ? reducedMotion : false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

class IntersectionObserverStub {
  readonly root = null;
  readonly rootMargin = "";
  readonly thresholds = [];
  constructor(private readonly callback: IntersectionObserverCallback) {}
  observe(target: Element) {
    this.callback([{ isIntersecting: true, target, intersectionRatio: 1 } as IntersectionObserverEntry], this as never);
  }
  unobserve() {}
  disconnect() {}
  takeRecords() {
    return [];
  }
}
window.IntersectionObserver = IntersectionObserverStub as unknown as typeof IntersectionObserver;

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
window.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;
window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
  reducedMotion = false;
});
