import Link from "next/link";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center gap-6 px-6 text-center">
      <h1 className="text-3xl font-semibold">SkillMatch</h1>
      <p className="text-gray-600">Find the roles you&apos;re actually a fit for.</p>
      <div className="flex gap-4">
        <Link href="/signup" className="rounded-md bg-gray-900 px-5 py-2 text-white">
          Sign up
        </Link>
        <Link href="/login" className="rounded-md border border-gray-300 px-5 py-2">
          Log in
        </Link>
      </div>
      <div className="flex gap-4 text-sm">
        <Link href="/profile" className="underline text-gray-600">
          Your profile
        </Link>
        <Link href="/jobs" className="underline text-gray-600">
          Browse jobs
        </Link>
        <Link href="/saved" className="underline text-gray-600">
          Saved jobs
        </Link>
        <Link href="/verify" className="underline text-gray-600">
          Verify identity
        </Link>
        <Link href="/admin/abuse" className="underline text-gray-600">
          Admin
        </Link>
      </div>
    </main>
  );
}
