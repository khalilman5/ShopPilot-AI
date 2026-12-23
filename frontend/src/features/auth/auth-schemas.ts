import { z } from "zod";

/** Same rules as the backend (api/auth): name 1-80, email address, password 8-128 characters.
 *  The backend checks them again; its messages are shown when it refuses. */
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;
export const NAME_MAX = 80;
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

const email = z
  .string()
  .trim()
  .min(1, "Indiquez votre adresse email.")
  .max(254, "Adresse email trop longue.")
  .regex(EMAIL, "Adresse email invalide.");

export const loginSchema = z.object({
  email,
  password: z.string().min(1, "Indiquez votre mot de passe.").max(PASSWORD_MAX, "Mot de passe trop long."),
});

export const registerSchema = z
  .object({
    name: z.string().trim().min(1, "Indiquez votre nom.").max(NAME_MAX, `Le nom doit contenir au plus ${NAME_MAX} caractères.`),
    email,
    password: z
      .string()
      .min(PASSWORD_MIN, `Le mot de passe doit contenir au moins ${PASSWORD_MIN} caractères.`)
      .max(PASSWORD_MAX, `Le mot de passe doit contenir au plus ${PASSWORD_MAX} caractères.`),
    confirm: z.string().min(1, "Confirmez votre mot de passe."),
  })
  .refine((values) => values.password === values.confirm, {
    path: ["confirm"],
    message: "Les deux mots de passe ne correspondent pas.",
  });

export type LoginValues = z.infer<typeof loginSchema>;
export type RegisterValues = z.infer<typeof registerSchema>;
