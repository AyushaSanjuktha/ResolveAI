import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ListChecks } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";

import { useAuth } from "@/context/AuthContext";
import { Button, Card, Field } from "@/components/ui";
import { toApiError } from "@/lib/utils";

const schema = z
  .object({
    full_name: z.string().min(2, "Enter your full name"),
    email: z.string().min(1, "Email is required").email("Enter a valid email address"),
    password: z
      .string()
      .min(8, "At least 8 characters")
      .regex(/[A-Z]/, "Add an uppercase letter")
      .regex(/[a-z]/, "Add a lowercase letter")
      .regex(/\d/, "Add a number")
      .regex(/[^A-Za-z0-9]/, "Add a special character"),
    confirm: z.string(),
  })
  .refine((values) => values.password === values.confirm, {
    message: "Passwords do not match",
    path: ["confirm"],
  });

type FormValues = z.infer<typeof schema>;

export default function RegisterPage() {
  const { register: createAccount } = useAuth();
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await createAccount({
        email: values.email,
        full_name: values.full_name,
        password: values.password,
      });
      toast.success("Account created. Sign in to continue.");
      navigate("/login", { replace: true });
    } catch (error) {
      setFormError(toApiError(error, "Registration failed."));
    }
  });

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-8">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center justify-center gap-2">
          <ListChecks className="h-6 w-6 text-primary" aria-hidden />
          <span className="text-lg font-semibold tracking-tight">ResolveAI</span>
        </div>

        <Card>
          <div className="border-b border-border px-5 py-4">
            <h1 className="text-base font-semibold">Create an account</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              New accounts start with the Employee role.
            </p>
          </div>

          <form className="flex flex-col gap-4 px-5 py-5" onSubmit={onSubmit} noValidate>
            <Field label="Full name" htmlFor="full_name" error={errors.full_name?.message}>
              <input id="full_name" className="input" {...register("full_name")} />
            </Field>

            <Field label="Email" htmlFor="email" error={errors.email?.message}>
              <input
                id="email"
                type="email"
                autoComplete="email"
                className="input"
                {...register("email")}
              />
            </Field>

            <Field
              label="Password"
              htmlFor="password"
              error={errors.password?.message}
              hint="At least 8 characters with upper and lower case, a number, and a special character."
            >
              <input
                id="password"
                type="password"
                autoComplete="new-password"
                className="input"
                {...register("password")}
              />
            </Field>

            <Field label="Confirm password" htmlFor="confirm" error={errors.confirm?.message}>
              <input
                id="confirm"
                type="password"
                autoComplete="new-password"
                className="input"
                {...register("confirm")}
              />
            </Field>

            {formError ? (
              <p className="text-sm text-destructive" role="alert">
                {formError}
              </p>
            ) : null}

            <Button type="submit" isLoading={isSubmitting}>
              Create account
            </Button>
          </form>
        </Card>

        <p className="mt-4 text-center text-sm text-muted-foreground">
          Already registered?{" "}
          <Link to="/login" className="font-medium text-primary hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}