import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { Link } from "react-router";

import { useLogin } from "@/api/queries/auth";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { AuthLayout } from "./auth-layout";
import { loginSchema, type LoginValues } from "./auth-schemas";
import { useNextParam } from "./use-next-param";

/** /connexion. On success the session cookie is set by the backend and the layout redirects. */
export function LoginPage() {
  const login = useLogin();
  const next = useNextParam();
  const form = useForm<LoginValues>({ resolver: zodResolver(loginSchema), defaultValues: { email: "", password: "" } });
  const { errors } = form.formState;

  const submit = form.handleSubmit((values) => {
    login.mutate(values, { onError: () => form.resetField("password") });
  });

  return (
    <AuthLayout
      title="Connexion"
      description="Retrouvez votre boutique et vos recommandations."
      footer={
        <>
          Pas encore de compte ?{" "}
          <Link to={`/inscription${next}`} className="font-semibold text-brand-strong underline-offset-4 hover:underline">
            Créer un compte
          </Link>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {login.error && (
          <Alert tone="error" title="Connexion impossible">
            {login.error.message}
          </Alert>
        )}
        <Field id="login-email" label="Adresse email" error={errors.email?.message}>
          <Input type="email" autoComplete="email" inputMode="email" autoFocus {...form.register("email")} />
        </Field>
        <Field id="login-password" label="Mot de passe" error={errors.password?.message}>
          <Input type="password" autoComplete="current-password" {...form.register("password")} />
        </Field>
        <Button type="submit" disabled={login.isPending} className="mt-2 w-full">
          {login.isPending && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
          {login.isPending ? "Connexion…" : "Se connecter"}
        </Button>
      </form>
    </AuthLayout>
  );
}
