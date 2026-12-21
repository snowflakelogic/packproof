import { useQuery } from '@tanstack/react-query'
import {
  LogOut,
  BookOpen,
  UserRound,
  Images,
  LayoutDashboard,
} from 'lucide-react'
import { Dashboard } from './Dashboard'
import { Library, Details } from './Artworks'
import { NewArtwork } from './ArtworkUpload'
import { Navigate, NavLink, Route, Routes } from 'react-router'
import { baseUrl } from './api'
import { ProductMaster } from './ProductMaster'
import { AccessError, authorizedGet } from './session'

const assignments = {
  designer: ['Designer', 'Prepare packaging artwork for review.'],
  design_lead: ['Design lead', 'Review the design and layout of each pack.'],
  brand_manager: [
    'Brand manager',
    'Review brand presentation and product messaging.',
  ],
  regulatory: ['Regulatory', 'Review mandatory declarations and claims.'],
  quality: ['Quality', 'Check the pack against product specifications.'],
  print_vendor: ['Print vendor', 'Confirm the final artwork is printable.'],
}

interface User {
  user_id: string
  email: string
  display_name: string
  role: keyof typeof assignments
}

function navigation({ isActive }: { isActive: boolean }) {
  return (
    'flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium ' +
    (isActive ? 'bg-[#153e36] text-white' : 'hover:bg-[#e3ede7]')
  )
}

export function Workspace({ onLogout }: { onLogout: () => void }) {
  const profile = useQuery<User>({
    queryKey: ['me'],
    queryFn: ({ signal }) => authorizedGet(`${baseUrl}/v1/auth/me`, signal),
    retry: false,
    networkMode: 'always',
  })

  if (profile.isPending)
    return (
      <p role="status" className="py-12 text-center">
        Checking your access…
      </p>
    )
  if (profile.isError) {
    const denied =
      profile.error instanceof AccessError && profile.error.status === 403
    return (
      <section className="mx-auto my-20 max-w-md space-y-5 rounded-xl border border-[#d8dfd9] bg-white p-8">
        <h1 className="text-xl font-semibold">Workspace unavailable</h1>
        <p role="alert">
          {denied
            ? 'Access has not been assigned. Contact your administrator.'
            : 'Could not check your access. Try again or sign in again.'}
        </p>
        <div className="flex gap-5">
          {!denied && (
            <button
              onClick={() => void profile.refetch()}
              className="cursor-pointer underline"
            >
              Retry
            </button>
          )}
          <button onClick={onLogout} className="cursor-pointer underline">
            Sign out
          </button>
        </div>
      </section>
    )
  }

  const user = profile.data
  const canUpload = user.role === 'designer'
  const [role, responsibility] = assignments[user.role]
  return (
    <>
      <div className="flex flex-wrap-reverse items-center justify-between gap-4 border-b border-[#d8dfd9] py-4">
        <nav aria-label="Workspace" className="flex flex-wrap gap-1">
          <NavLink className={navigation} to="/dashboard">
            <LayoutDashboard size={16} aria-hidden="true" />
            Dashboard
          </NavLink>
          <NavLink className={navigation} to="/artworks">
            <Images size={16} aria-hidden="true" />
            Artworks
          </NavLink>
          <NavLink className={navigation} to="/products">
            <BookOpen size={16} aria-hidden="true" />
            Product master
          </NavLink>
          <NavLink className={navigation} to="/access">
            <UserRound size={16} aria-hidden="true" />
            {user.role === 'designer' ? 'Design access' : 'Review access'}
          </NavLink>
        </nav>
        <div className="flex min-w-0 items-center gap-4">
          <div className="min-w-0 text-sm sm:text-right">
            <p className="font-semibold">{role}</p>
            <p className="truncate text-xs text-[#526961]">{user.email}</p>
          </div>
          <button
            type="button"
            onClick={onLogout}
            className="flex shrink-0 cursor-pointer items-center gap-2 rounded-lg border border-[#cdd9d2] bg-white px-3 py-2 text-sm font-medium hover:bg-emerald-50"
          >
            <LogOut size={16} aria-hidden="true" />
            Sign out
          </button>
        </div>
      </div>
      <div className="py-8 sm:py-12">
        <Routes>
          <Route
            path="/dashboard"
            element={<Dashboard designer={canUpload} />}
          />
          <Route
            path="/artworks"
            element={<Library canUpload={canUpload} role={user.role} />}
          />
          <Route
            path="/artworks/new"
            element={
              canUpload ? <NewArtwork /> : <Navigate replace to="/artworks" />
            }
          />
          <Route
            path="/artworks/:id"
            element={<Details canUpload={canUpload} />}
          />
          <Route path="/products" element={<ProductMaster />} />
          <Route
            path="/access"
            element={
              <section className="max-w-xl space-y-4 rounded-2xl border border-[#d8dfd9] bg-white p-8">
                <h1 className="text-2xl font-semibold">{role}</h1>
                <p>{responsibility}</p>
                <p className="text-sm leading-6 text-[#526961]">
                  You can view the product master, ordered ingredients and
                  approved claims. You can preview all artwork versions.
                  {canUpload &&
                    ' You can also upload new artworks and revisions.'}
                </p>
              </section>
            }
          />
          <Route path="*" element={<Navigate to="/products" replace />} />
        </Routes>
      </div>
    </>
  )
}
