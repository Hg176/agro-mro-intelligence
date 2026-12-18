/** Skeleton da casca enquanto GET /me carrega (menu e barra superior sem conteúdo). */
export function CascaCarregando() {
  return (
    <div
      role="status"
      aria-label="Carregando sua sessão"
      className="flex min-h-screen flex-col bg-background lg:flex-row"
    >
      <div className="h-16 bg-verde-900 lg:hidden" />
      <div className="hidden h-screen w-[248px] shrink-0 bg-verde-900 px-esp-16 pt-7 lg:block">
        <div className="mx-2 size-10 rounded-[11px] bg-verde-800 [--cor-brilho:rgb(255_255_255/0.07)] motion-safe:brilho-skeleton" />
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <div
            key={i}
            className="mt-4 h-11 rounded-md bg-verde-800 [--cor-brilho:rgb(255_255_255/0.07)] motion-safe:brilho-skeleton"
          />
        ))}
      </div>
      <div className="flex-1 px-4 pt-5 sm:px-6 lg:px-10 lg:pt-8">
        <div className="mx-auto flex max-w-[1200px] flex-col gap-7">
          <div className="h-12 max-w-[460px] rounded-md bg-borda motion-safe:brilho-skeleton" />
          <div className="h-20 rounded-xl bg-borda motion-safe:brilho-skeleton" />
          <div className="h-28 rounded-xl bg-borda motion-safe:brilho-skeleton" />
        </div>
      </div>
      <span className="sr-only">Carregando…</span>
    </div>
  );
}
