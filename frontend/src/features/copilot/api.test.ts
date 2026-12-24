// Marketing Copilot (Partie 2) : le corps envoyé doit suivre le contrat du backend
// (MessageCreate, extra="forbid" : un champ inconnu comme `language` donne 422).
import { AxiosError, type InternalAxiosRequestConfig } from "axios";
import { afterEach, describe, expect, it } from "vitest";

import { http } from "@/api/client";
import { api } from "./api";

const defaultAdapter = http.defaults.adapter;
afterEach(() => {
  http.defaults.adapter = defaultAdapter;
});

function capture() {
  const sent: InternalAxiosRequestConfig[] = [];
  http.defaults.adapter = async (config) => {
    sent.push(config);
    if (!config.url?.endsWith("/messages")) throw new AxiosError("unexpected", "ERR_BAD_REQUEST", config);
    return { data: { ok: true }, status: 201, statusText: "Created", headers: {}, config };
  };
  return sent;
}

describe("Copilot API", () => {
  it("sends the reply language as response_language", async () => {
    const sent = capture();
    await api.sendMessage("c 1", "Bonjour", "French");
    expect(sent).toHaveLength(1);
    expect(sent[0]!.method).toBe("post");
    expect(sent[0]!.url).toBe("/api/copilot/conversations/c%201/messages");
    const body = JSON.parse(sent[0]!.data as string) as Record<string, unknown>;
    expect(body).toEqual({ content: "Bonjour", response_language: "French" });
    expect(body).not.toHaveProperty("language");
  });

  it("sends only the content when no language is chosen", async () => {
    const sent = capture();
    await api.sendMessage("c1", "Bonjour");
    expect(JSON.parse(sent[0]!.data as string)).toEqual({ content: "Bonjour" });
  });
});
