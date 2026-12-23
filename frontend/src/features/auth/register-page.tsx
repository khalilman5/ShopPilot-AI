import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { Link } from "react-router";

import { useRegister } from "@/api/queries/auth";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { AuthLayout } from "./auth-layout";
import { PASSWORD_MIN, registerSchema, type RegisterValues } from "./auth-schemas";
import { useNextParam } from "./use-next-param";

const FIELDS = ["name", "email", "password"] as const;

/** /inscription. The backend creates the account and opens the session in the same call. */
export function RegisterPage() {
  const registration = useRegister();
  const next = useNextParam();
  const form = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { name: "", email: "", password: "", confirm: "" },
  });
  const { errors } = form.formState;

  const submit = form.handleSubmit(({ name, email, password }) => {
    registration.mutate(
      { name, email, password },
      {
        onError: (error) => {
          // A refusal that names a field (email already used, password rule…) is shown on that field.
          const field = FIELDS.find((name) => name === error.field);
          if (field) form.setError(field, { message: error.message }, { shouldFocus: true });
        },
      },
    );
  });
  const formError = registration.error && !FIELDS.some((name) => name === registration.error.field) ? registration.error : null;

  return (
    <AuthLayout
      title="Créer un compte"
      description="Votre boutique, vos produits et vos analyses restent liés à votre compte."
      footer={
        <>
          Déjà un compte ?{" "}
          <Link to={`/connexion${next}`} className="font-semibold text-brand-strong underline-offset-4 hover:underline">
            Se connecter
          </Link>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {formError && (
          <Alert tone="error" title="Inscription impossible">
            {formError.message}
          </Alert>
        )}
        <Field id="register-name" label="Nom" error={errors.name?.message}>
          <Input autoComplete="name" autoFocus {...form.register("name")} />
        </Field>
        <Field id="register-email" label="Adresse email" error={errors.email?.message}>
          <Input type="email" autoComplete="email" inputMode="email" {...form.register("email")} />
        </Field>
        <Field id="register-password" label="Mot de passe" hint={`Au moins ${PASSWORD_MIN} caractères.`} error={errors.password?.message}>
          <Input type="password" autoComplete="new-password" {...form.register("password")} />
        </Field>
        <Field id="register-confirm" label="Confirmer le mot de passe" error={errors.confirm?.message}>
          <Input type="password" autoComplete="new-password" {...form.register("confirm")} />
        </Field>
        <Button type="submit" disabled={registration.isPending} className="mt-2 w-full">
          {registration.isPending && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
          {registration.isPending ? "Création du compte…" : "Créer mon compte"}
        </Button>
      </form>
    </AuthLayout>
  );
}
