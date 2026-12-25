"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Me, getMe, isSignedIn, logout } from "@/lib/api-client";

const MEMBER_LINKS = [
  { href: "/jobs", label: "Feed" },
  { href: "/saved", label: "Saved" },
  { href: "/profile", label: "Profile" },
  { href: "/verify", label: "Verify" },
];

export function Header() {
  const pathname = usePathname();
  const router = useRouter();
  // undefined while we don't know yet, so signed-in users don't see a flash of "Log in".
  const [me, setMe] = useState<Me | null | undefined>(undefined);

  useEffect(() => {
    let live = true;
    (isSignedIn() ? getMe() : Promise.resolve(null)).then(
      (user) => live && setMe(user),
      () => live && setMe(null)
    );
    return () => {
      live = false;
    };
  }, [pathname]);

  async function handleLogout() {
    await logout();
    setMe(null);
    router.push("/login");
  }

  const links = me
    ? [...MEMBER_LINKS, ...(me.is_admin ? [{ href: "/admin/abuse", label: "Admin" }] : [])]
    : [{ href: "/jobs", label: "Jobs" }];

  return (
    <header className="border-b border-gray-200">
      <nav className="mx-auto flex max-w-3xl flex-wrap items-center gap-x-5 gap-y-2 px-6 py-3 text-sm">
        <Link href="/" className="mr-auto text-base font-semibold">
          SkillMatch
        </Link>
        {me !== undefined &&
          links.map(({ href, label }) => {
            const active = pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={active ? "font-medium text-gray-900" : "text-gray-600 hover:text-gray-900"}
              >
                {label}
              </Link>
            );
          })}
        {me === null && (
          <>
            <Link href="/login" className="text-gray-600 hover:text-gray-900">
              Log in
            </Link>
            <Link href="/signup" className="rounded-md bg-gray-900 px-3 py-1.5 text-white">
              Sign up
            </Link>
          </>
        )}
        {me && (
          <button type="button" onClick={handleLogout} className="text-gray-600 hover:text-gray-900">
            Log out
          </button>
        )}
      </nav>
    </header>
  );
}
