import React, { useState } from 'react';
import {
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  Clock,
  FileText,
  Globe,
  Loader2,
  Mail,
  MapPin,
  MessageSquare,
  Phone,
  ShieldCheck,
  Sparkles,
  Star,
  UserRound,
  X,
  XCircle,
} from 'lucide-react';
import type { CustomerAuthSession } from './session.ts';
import type {
  CompanyDetail,
  CompanyPackage,
  CompanyService,
  CompanySummary,
  CustomerOrder,
} from './types.ts';
import {
  ErrorPanel,
  LoadingPanel,
  errorText,
  formatDateTime,
  money,
  panelClass,
  paymentLabel,
  statusClass,
  statusLabel,
  useAsyncData,
} from './ui.tsx';

interface ComposerTarget {
  service: CompanyService;
  packageRow?: CompanyPackage;
}

function isQuotePackage(packageRow: CompanyPackage): boolean {
  return packageRow.is_quote_based && packageRow.price_cents === null;
}

function packagePrice(packageRow: CompanyPackage): string {
  if (isQuotePackage(packageRow)) return 'Custom quotation';
  if (packageRow.price_cents === null || packageRow.price_cents <= 0) {
    return 'Pricing unavailable';
  }
  return money(packageRow.price_cents, packageRow.currency);
}

function safeWebsiteUrl(website: string): string {
  return /^https?:\/\//i.test(website) ? website : `https://${website}`;
}

function joinList(items: string[]): string {
  if (items.length <= 1) return items.join('');
  if (items.length === 2) return `${items[0]} and ${items[1]}`;
  return `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`;
}

function questionsForService(
  questions: CompanyDetail['requirement_questions'],
  service: CompanyService,
): CompanyDetail['requirement_questions'] {
  const relevant = questions.filter((question) => {
    const categories = question.categories ?? [];
    const services = question.services ?? [];
    if (categories.length === 0 && services.length === 0) return true;
    if (services.length > 0 && services.includes(service.code)) return true;
    if (categories.length > 0 && service.category && categories.includes(service.category)) {
      return true;
    }
    return false;
  });
  return relevant;
}

export function CompanyDetailView({
  session,
  companyId,
  summary,
  onBack,
  onAsk,
  onSupport,
}: {
  session: CustomerAuthSession;
  companyId: number;
  summary?: CompanySummary;
  onBack: () => void;
  onAsk: (prompt: string) => void;
  onSupport: (company: CompanySummary) => void;
}) {
  const detail = useAsyncData(
    () => session.request<CompanyDetail>(`/api/customer/companies/${companyId}`),
    `company-${companyId}`,
  );
  const [composer, setComposer] = useState<ComposerTarget | null>(null);

  if (detail.status === 'loading') return <LoadingPanel label="Loading company details…" />;
  if (detail.status === 'error' || !detail.data) {
    return <ErrorPanel message={detail.error ?? 'Could not load this company.'} onRetry={detail.reload} />;
  }
  const company = detail.data;
  const policies = company.policies.filter((policy) => policy.kind !== 'faq');
  const faqs = company.policies.filter((policy) => policy.kind === 'faq');
  const contactWebsite =
    company.website_status === 'verified' ? (company.website_url ?? '').trim() : '';
  const contactEmail =
    company.email_status === 'verified' ? (company.contact_email ?? '').trim() : '';
  const contactPhone =
    company.phone_status === 'verified' ? (company.phone ?? '').trim() : '';
  const contactLocation =
    company.location_status === 'verified' || company.location_status === 'city_only'
      ? (company.location ?? '').trim()
      : '';
  const missingChannels = [
    !contactLocation ? 'location' : null,
    !contactWebsite ? 'website' : null,
    !contactEmail ? 'email' : null,
    !contactPhone ? 'phone' : null,
  ].filter((value): value is string => Boolean(value));
  const coreContactsMissing = !contactWebsite && !contactEmail && !contactPhone;
  const unavailableSummary =
    missingChannels.length > 0
      ? `${joinList(missingChannels).replace(/^./, (first) => first.toUpperCase())} ${
          missingChannels.length === 1 ? 'is' : 'are'
        } not published for this company.${
          coreContactsMissing
            ? ' Use “Open company support” to get in touch.'
            : ''
        }`
      : '';

  return (
    <div className="space-y-3">
      <button
        type="button"
        onClick={onBack}
        className="inline-flex items-center gap-1 text-[11px] text-ink-400 hover:text-ink-100"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> All companies
      </button>

      <div className={`${panelClass} p-5`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-lg font-semibold">{company.name}</h1>
            <p className="mt-0.5 text-[11px] text-ink-400">
              {company.industry}
              {company.founded_year ? ` · established ${company.founded_year}` : ''}
            </p>
            {company.tagline && <p className="mt-2 text-sm text-brand-200">{company.tagline}</p>}
          </div>
        </div>
        {company.description && (
          <p className="mt-3 text-[11px] leading-relaxed text-ink-400">{company.description}</p>
        )}

        <div className="mt-3 flex min-w-0 max-w-full flex-wrap items-center gap-2 text-[10px] text-ink-400">
          {contactLocation && (
            <span
              title={
                company.location_status === 'city_only'
                  ? 'City-level location'
                  : 'Company location'
              }
              className="inline-flex min-w-0 max-w-full items-center gap-1 rounded-lg border border-ink-800 bg-ink-950/40 px-2 py-1"
            >
              <MapPin className="h-3 w-3 shrink-0 text-brand-400" />{' '}
              <span className="min-w-0 break-words">{contactLocation}</span>
            </span>
          )}
          {contactWebsite && (
            <a
              href={safeWebsiteUrl(contactWebsite)}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex min-w-0 max-w-full items-center gap-1 rounded-lg border border-ink-800 bg-ink-950/40 px-2 py-1 text-ink-300 hover:text-brand-200"
            >
              <Globe className="h-3 w-3 shrink-0 text-brand-400" />
              <span className="min-w-0 break-all">{contactWebsite}</span>
            </a>
          )}
          {contactEmail && (
            <a
              href={`mailto:${contactEmail}`}
              className="inline-flex min-w-0 max-w-full items-center gap-1 rounded-lg border border-ink-800 bg-ink-950/40 px-2 py-1 text-ink-300 hover:text-brand-200"
            >
              <Mail className="h-3 w-3 shrink-0 text-brand-400" />
              <span className="min-w-0 break-all">{contactEmail}</span>
            </a>
          )}
          {contactPhone && (
            <a
              href={`tel:${contactPhone}`}
              className="inline-flex min-w-0 max-w-full items-center gap-1 rounded-lg border border-ink-800 bg-ink-950/40 px-2 py-1 text-ink-300 hover:text-brand-200"
            >
              <Phone className="h-3 w-3 shrink-0 text-brand-400" />{' '}
              <span className="min-w-0 break-words">{contactPhone}</span>
            </a>
          )}
          {unavailableSummary && (
            <span className="inline-flex min-w-0 max-w-full items-start rounded-lg border border-ink-800/70 bg-ink-950/30 px-2 py-1 leading-relaxed text-ink-500">
              <span className="min-w-0 break-words">{unavailableSummary}</span>
            </span>
          )}
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => onSupport(summary ?? company)}
            className="sp-btn-primary px-3 py-1.5 text-[10px]"
          >
            <MessageSquare className="h-3 w-3" /> Open company support
          </button>
          <button
            type="button"
            onClick={() => onAsk(`I am interested in ${company.name}. What do they offer?`)}
            className="sp-btn-secondary px-3 py-1.5 text-[10px]"
          >
            <Sparkles className="h-3 w-3" /> Ask the assistant
          </button>
        </div>
      </div>

      {(company.about || company.mission || company.vision) && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          {company.about && (
            <section className={`${panelClass} p-4`}>
              <h2 className="text-xs font-semibold text-ink-200">About the company</h2>
              <p className="mt-2 whitespace-pre-wrap text-[10px] leading-relaxed text-ink-400">
                {company.about}
              </p>
            </section>
          )}
          {company.mission && (
            <section className={`${panelClass} p-4`}>
              <h2 className="text-xs font-semibold text-ink-200">Mission</h2>
              <p className="mt-2 whitespace-pre-wrap text-[10px] leading-relaxed text-ink-400">
                {company.mission}
              </p>
            </section>
          )}
          {company.vision && (
            <section className={`${panelClass} p-4`}>
              <h2 className="text-xs font-semibold text-ink-200">Vision</h2>
              <p className="mt-2 whitespace-pre-wrap text-[10px] leading-relaxed text-ink-400">
                {company.vision}
              </p>
            </section>
          )}
        </div>
      )}

      <section className={`${panelClass} p-4`}>
        <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
          <UserRound className="h-3.5 w-3.5 text-brand-400" /> Company owner
        </h2>
        {company.owner_name ? (
          <div className="mt-2 flex min-w-0 flex-wrap items-start gap-3">
            <div
              aria-hidden="true"
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-brand-500/30 bg-brand-500/10 text-xs font-semibold text-brand-200"
            >
              {company.owner_name
                .split(/\s+/)
                .filter(Boolean)
                .slice(0, 2)
                .map((part) => part[0]?.toUpperCase() ?? '')
                .join('')}
            </div>
            <div className="min-w-0">
              <p className="break-words text-[12px] font-medium text-ink-100">
                {company.owner_name}
              </p>
              {company.owner_role && (
                <p className="mt-0.5 break-words text-[10px] text-brand-200">
                  {company.owner_role}
                </p>
              )}
              {company.owner_bio && (
                <p className="mt-1.5 max-w-3xl whitespace-pre-wrap break-words text-[10px] leading-relaxed text-ink-400">
                  {company.owner_bio}
                </p>
              )}
            </div>
          </div>
        ) : (
          <p className="mt-2 text-[10px] leading-relaxed text-ink-500">
            No owner or founder profile is recorded for this company.
          </p>
        )}
      </section>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[1.5fr_1fr]">
        <section className={`${panelClass} p-4`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <BookOpen className="h-3.5 w-3.5 text-brand-400" /> Services and packages
            </h2>
            <span className="text-[9px] text-ink-500">
              {company.services.length} services · {company.packages.length} packages
            </span>
          </div>
          <div className="mt-3 space-y-3">
            {company.services.map((service) => (
              <article key={service.id} className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <h3 className="text-[12px] font-medium text-ink-100">{service.name}</h3>
                      {service.category && (
                        <span className="rounded bg-ink-800 px-1.5 py-0.5 text-[8px] uppercase tracking-wider text-ink-400">
                          {service.category}
                        </span>
                      )}
                    </div>
                    {(service.full_description || service.description) && (
                      <p className="mt-1 text-[10px] leading-relaxed text-ink-400">
                        {service.full_description || service.description}
                      </p>
                    )}
                  </div>
                  {service.packages.length === 0 && (
                    <button
                      type="button"
                      onClick={() => setComposer({ service })}
                      className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
                    >
                      <FileText className="h-3 w-3" /> Request quotation
                    </button>
                  )}
                </div>

                <div className="mt-2 flex flex-wrap gap-2 text-[9px] text-ink-500">
                  {service.duration && (
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3" /> {service.duration}
                    </span>
                  )}
                  {service.price_note && <span>{service.price_note}</span>}
                </div>

                {(service.features.length > 0 ||
                  service.deliverables.length > 0 ||
                  service.requirements.length > 0 ||
                  service.terms) && (
                  <details className="mt-2 rounded-lg border border-ink-800/70 bg-ink-900/30 p-2">
                    <summary className="cursor-pointer text-[10px] text-ink-400 hover:text-ink-200">
                      Service details, deliverables and terms
                    </summary>
                    <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
                      {service.features.length > 0 && (
                        <div>
                          <div className="text-[9px] uppercase tracking-wider text-ink-500">Includes</div>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                            {service.features.map((item) => (
                              <li key={item}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {service.deliverables.length > 0 && (
                        <div>
                          <div className="text-[9px] uppercase tracking-wider text-ink-500">Deliverables</div>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                            {service.deliverables.map((item) => (
                              <li key={item}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {service.requirements.length > 0 && (
                        <div>
                          <div className="text-[9px] uppercase tracking-wider text-ink-500">You provide</div>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                            {service.requirements.map((item) => (
                              <li key={item}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {service.terms && (
                        <div>
                          <div className="text-[9px] uppercase tracking-wider text-ink-500">Terms</div>
                          <p className="mt-1 text-[10px] leading-relaxed text-ink-400">{service.terms}</p>
                        </div>
                      )}
                    </div>
                  </details>
                )}

                {service.packages.length > 0 && (
                  <div className="mt-3 space-y-2">
                    {service.packages.map((packageRow) => (
                      <div
                        key={packageRow.id}
                        className="rounded-lg border border-ink-800 bg-ink-950/60 p-3"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="text-[11px] font-medium text-ink-100">
                              {packageRow.name}
                            </div>
                            {packageRow.description && (
                              <p className="mt-0.5 text-[10px] leading-relaxed text-ink-400">
                                {packageRow.description}
                              </p>
                            )}
                          </div>
                          <div className="text-right">
                            <div className="rounded-md border border-ink-700 bg-ink-900 px-2 py-0.5 font-mono text-[10px] text-brand-200">
                              {packagePrice(packageRow)}
                            </div>
                            {packageRow.pricing_note && (
                              <div className="mt-1 max-w-[180px] text-[8px] leading-snug text-ink-500">
                                {packageRow.pricing_note}
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="mt-1.5 flex flex-wrap gap-2 text-[9px] text-ink-500">
                          {packageRow.duration && (
                            <span className="inline-flex items-center gap-1">
                              <Clock className="h-3 w-3" /> {packageRow.duration}
                            </span>
                          )}
                          {packageRow.revisions && <span>{packageRow.revisions}</span>}
                        </div>

                        {(packageRow.features.length > 0 ||
                          packageRow.deliverables.length > 0 ||
                          packageRow.requirements.length > 0 ||
                          packageRow.terms) && (
                          <details className="mt-2 text-[10px]">
                            <summary className="cursor-pointer text-[10px] text-ink-400 hover:text-ink-200">
                              Package details
                            </summary>
                            <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
                              {packageRow.features.length > 0 && (
                                <div>
                                  <div className="text-[9px] uppercase tracking-wider text-ink-500">
                                    Features
                                  </div>
                                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                                    {packageRow.features.map((item) => (
                                      <li key={item}>{item}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              {packageRow.deliverables.length > 0 && (
                                <div>
                                  <div className="text-[9px] uppercase tracking-wider text-ink-500">
                                    Deliverables
                                  </div>
                                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                                    {packageRow.deliverables.map((item) => (
                                      <li key={item}>{item}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              {packageRow.requirements.length > 0 && (
                                <div>
                                  <div className="text-[9px] uppercase tracking-wider text-ink-500">
                                    You provide
                                  </div>
                                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                                    {packageRow.requirements.map((item) => (
                                      <li key={item}>{item}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              {packageRow.terms && (
                                <div>
                                  <div className="text-[9px] uppercase tracking-wider text-ink-500">
                                    Terms
                                  </div>
                                  <p className="mt-1 text-[10px] leading-relaxed text-ink-400">
                                    {packageRow.terms}
                                  </p>
                                </div>
                              )}
                            </div>
                          </details>
                        )}

                        <div className="mt-2 flex justify-end">
                          <button
                            type="button"
                            onClick={() => setComposer({ service, packageRow })}
                            className="sp-btn-primary px-2.5 py-1.5 text-[10px]"
                          >
                            <FileText className="h-3 w-3" />
                            {isQuotePackage(packageRow)
                              ? 'Request quotation'
                              : packageRow.price_cents === null || packageRow.price_cents <= 0
                                ? 'Pricing unavailable'
                                : 'Prepare order'}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </article>
            ))}
          </div>
        </section>

        <div className="space-y-3">
          <section className={`${panelClass} p-4`}>
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <ShieldCheck className="h-3.5 w-3.5 text-brand-400" /> Policies
            </h2>
            <div className="mt-3 space-y-2">
              {policies.map((policy) => (
                <details key={policy.id} className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
                  <summary className="cursor-pointer text-[11px] font-medium text-ink-200">
                    <span className="mr-1 rounded bg-ink-800 px-1 py-0.5 text-[8px] uppercase text-ink-400">
                      {policy.kind}
                    </span>
                    {policy.title}
                  </summary>
                  <p className="mt-2 whitespace-pre-wrap text-[10px] leading-relaxed text-ink-400">
                    {policy.content}
                  </p>
                </details>
              ))}
              {policies.length === 0 && (
                <p className="text-[10px] text-ink-500">No public policies are published.</p>
              )}
            </div>
          </section>

          <section className={`${panelClass} p-4`}>
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <BookOpen className="h-3.5 w-3.5 text-brand-400" /> Frequently asked questions
            </h2>
            <div className="mt-3 space-y-2">
              {faqs.map((faq) => (
                <details key={faq.id} className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
                  <summary className="cursor-pointer text-[11px] font-medium text-ink-200">
                    {faq.title}
                  </summary>
                  <p className="mt-2 whitespace-pre-wrap text-[10px] leading-relaxed text-ink-400">
                    {faq.content}
                  </p>
                </details>
              ))}
              {faqs.length === 0 && (
                <p className="text-[10px] text-ink-500">No public FAQs are published.</p>
              )}
            </div>
          </section>
        </div>
      </div>

      {company.testimonials.length > 0 && (
        <section className={`${panelClass} p-4`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <Star className="h-3.5 w-3.5 text-brand-400" /> Customer testimonials
            </h2>
          </div>
          <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
            {company.testimonials.map((testimonial) => (
              <figure
                key={testimonial.id}
                className="rounded-xl border border-ink-800 bg-ink-950/40 p-3"
              >
                <div className="flex items-center gap-1 text-brand-300">
                  {Array.from({ length: 5 }).map((_, index) => (
                    <Star
                      key={index}
                      className={`h-3 w-3 ${
                        testimonial.rating && index < testimonial.rating
                          ? 'fill-current'
                          : 'text-ink-600'
                      }`}
                    />
                  ))}
                </div>
                <figcaption className="mt-2 text-[11px] font-medium text-ink-100">
                  {testimonial.title}
                </figcaption>
                <blockquote className="mt-1 text-[10px] leading-relaxed text-ink-400">
                  “{testimonial.content}”
                </blockquote>
                <div className="mt-2 text-[9px] text-ink-500">
                  {testimonial.author_name}
                  {testimonial.author_role ? ` · ${testimonial.author_role}` : ''}
                </div>
              </figure>
            ))}
          </div>
        </section>
      )}

      {composer && (
        <OrderComposer
          session={session}
          company={company}
          target={composer}
          onClose={() => setComposer(null)}
        />
      )}
    </div>
  );
}

function OrderComposer({
  session,
  company,
  target,
  onClose,
}: {
  session: CustomerAuthSession;
  company: CompanyDetail;
  target: ComposerTarget;
  onClose: () => void;
}) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<CustomerOrder | null>(null);
  const [actionBusy, setActionBusy] = useState<'confirm' | 'cancel' | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const { service, packageRow } = target;
  const quoteBased = packageRow
    ? isQuotePackage(packageRow) ||
      packageRow.price_cents === null ||
      packageRow.price_cents <= 0
    : true;
  const itemName = packageRow ? `${packageRow.name} (${service.name})` : service.name;
  const questions = questionsForService(company.requirement_questions ?? [], service);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    const missingRequired = questions.filter(
      (question) => question.required && !(answers[question.key] ?? '').trim(),
    );
    if (missingRequired.length > 0) {
      setError(
        `Please complete the required question${
          missingRequired.length === 1 ? '' : 's'
        }: ${missingRequired.map((question) => question.label).join(', ')}`,
      );
      return;
    }
    setBusy(true);
    setError(null);
    const requirements: Record<string, string> = {};
    for (const [key, value] of Object.entries(answers)) {
      const trimmed = value.trim();
      if (trimmed) requirements[key] = trimmed;
    }
    try {
      const order = await session.request<CustomerOrder>('/api/customer/orders', {
        method: 'POST',
        body: JSON.stringify({
          company_id: company.id,
          package_id: packageRow?.id ?? undefined,
          service_id: packageRow ? undefined : service.id,
          requirements,
          customer_notes: notes.trim() || undefined,
          request_quotation: quoteBased,
        }),
      });
      setCreated(order);
    } catch (error: unknown) {
      setError(errorText(error, 'Could not prepare the draft request. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  const act = async (action: 'confirm' | 'cancel') => {
    if (!created || actionBusy) return;
    setActionBusy(action);
    setActionError(null);
    try {
      const updated =
        action === 'confirm'
          ? await session.request<CustomerOrder>(`/api/customer/orders/${created.id}/confirm`, {
              method: 'POST',
            })
          : await session.request<CustomerOrder>(`/api/customer/orders/${created.id}/cancel`, {
              method: 'POST',
              body: JSON.stringify({ reason: 'Discarded draft in the portal.' }),
            });
      setCreated(updated);
    } catch (error: unknown) {
      setActionError(errorText(error, 'The order action failed. Please try again.'));
    } finally {
      setActionBusy(null);
    }
  };

  const createdQuoteBased = created?.items.some((item) => item.is_quote_based) ?? false;

  return (
    <div className="fixed inset-0 z-[70] flex justify-end bg-scrim/70 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-xl flex-col border-l border-ink-800 bg-ink-950 shadow-2xl">
        <header className="flex items-center gap-2 border-b border-ink-800 px-4 py-3">
          <FileText className="h-4 w-4 text-brand-400" />
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold">
              {created ? `Draft request ${created.order_ref}` : quoteBased ? 'Request a quotation' : 'Prepare an order'}
            </div>
            <div className="text-[9px] uppercase tracking-wider text-ink-500">
              {company.name} · published catalogue
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="ml-auto rounded-lg border border-ink-700 px-2 py-1 text-[10px] text-ink-300 hover:bg-ink-800"
          >
            <X className="inline h-3 w-3" /> Close
          </button>
        </header>

        <div className="flex-1 space-y-4 overflow-y-auto p-4">
          {!created && (
            <form onSubmit={submit} className="space-y-4">
              <div className="rounded-xl border border-ink-800 bg-ink-900/40 p-3">
                <div className="text-[9px] uppercase tracking-wider text-ink-500">Selected item</div>
                <div className="mt-1 text-[12px] font-medium text-ink-100">{itemName}</div>
                <div className="mt-0.5 font-mono text-[11px] text-brand-200">
                  {packageRow ? packagePrice(packageRow) : 'Custom quotation after scoping'}
                </div>
                {packageRow?.duration && (
                  <div className="mt-1 text-[10px] text-ink-400">Duration: {packageRow.duration}</div>
                )}
                {packageRow?.pricing_note && (
                  <p className="mt-1 text-[9px] leading-relaxed text-ink-500">
                    {packageRow.pricing_note}
                  </p>
                )}
              </div>

              <p className="rounded-xl border border-amber-500/20 bg-amber-500/5 px-3 py-2 text-[10px] leading-relaxed text-amber-100/80">
                <ShieldCheck className="mr-1 inline h-3 w-3 text-amber-300" />
                Submitting this form only prepares a draft. Nothing is ordered and no payment is
                taken until you explicitly confirm the draft. Prices are fixed by the backend from
                the company catalogue.
              </p>

              {questions.length > 0 && (
                <div className="space-y-3">
                  <div>
                    <h3 className="text-xs font-semibold text-ink-200">
                      Tell {company.name} about your {service.name} needs
                    </h3>
                    <p className="mt-1 text-[9px] leading-relaxed text-ink-500">
                      Questions are tailored to the selected service. Fields marked Required
                      must be completed; optional questions and additional notes can be left
                      blank and confirmed with the company later.
                    </p>
                  </div>
                  {questions.map((question) => (
                    <label key={question.key} className="block">
                      <span className="flex flex-wrap items-center gap-1.5">
                        <span className="text-[10px] font-medium text-ink-300">
                          {question.label}
                        </span>
                        <span
                          className={`rounded border px-1.5 py-0.5 text-[8px] uppercase tracking-wider ${
                            question.required
                              ? 'border-rose-500/30 bg-rose-500/10 text-rose-300'
                              : 'border-ink-800 bg-ink-900/60 text-ink-500'
                          }`}
                        >
                          {question.required ? 'Required' : 'Optional'}
                        </span>
                      </span>
                      <span className="mt-0.5 block text-[9px] leading-relaxed text-ink-500">
                        {question.prompt}
                      </span>
                      <textarea
                        value={answers[question.key] ?? ''}
                        onChange={(event) => {
                          setAnswers((current) => ({
                            ...current,
                            [question.key]: event.target.value,
                          }));
                          setError(null);
                        }}
                        rows={2}
                        aria-required={question.required ? true : undefined}
                        maxLength={1500}
                        placeholder={question.placeholder || 'Share a short example…'}
                        className="mt-1 w-full resize-y rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-1.5 text-[10px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
                      />
                    </label>
                  ))}
                </div>
              )}

              {packageRow && packageRow.requirements.length > 0 && (
                <div className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
                  <div className="text-[9px] uppercase tracking-wider text-ink-500">
                    Helpful to prepare
                  </div>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                    {packageRow.requirements.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              <label className="block">
                <span className="text-[10px] font-medium text-ink-300">
                  Additional notes{' '}
                  <span className="rounded border border-ink-800 bg-ink-900/60 px-1.5 py-0.5 text-[8px] uppercase tracking-wider text-ink-500">
                    Optional
                  </span>
                </span>
                <textarea
                  value={notes}
                  onChange={(event) => {
                    setNotes(event.target.value);
                    setError(null);
                  }}
                  rows={3}
                  maxLength={4000}
                  className="mt-1 w-full resize-y rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-1.5 text-[10px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
                  placeholder="e.g. Preferred start date, budget range or links to existing assets"
                />
              </label>

              {error && (
                <p role="alert" className="text-[10px] text-rose-300">
                  {error}
                </p>
              )}

              <div className="flex flex-wrap justify-end gap-2">
                <button type="button" onClick={onClose} className="sp-btn-secondary px-3 py-1.5 text-[10px]">
                  Cancel
                </button>
                <button type="submit" disabled={busy} className="sp-btn-primary px-3 py-1.5 text-[10px]">
                  {busy ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <FileText className="h-3 w-3" />
                  )}
                  Prepare draft
                </button>
              </div>
            </form>
          )}

          {created && (
            <div className="space-y-3">
              <div className="rounded-xl border border-ink-800 bg-ink-900/40 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-brand-200">{created.order_ref}</span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[9px] ${statusClass(created.status)}`}
                  >
                    {statusLabel(created.status)}
                  </span>
                </div>
                <div className="mt-2 text-[12px] font-medium text-ink-100">{itemName}</div>
                <div className="mt-0.5 font-mono text-[11px] text-brand-200">
                  {createdQuoteBased
                    ? 'Quote-based — no price fixed yet'
                    : money(created.total_cents, created.currency)}
                </div>
                <div className="mt-1 text-[10px] text-ink-400">
                  {paymentLabel(created.payment_status)}
                </div>
                {created.quotation_ref && typeof created.quotation_amount_cents === 'number' && (
                  <div className="mt-2 rounded-lg border border-amber-500/20 bg-amber-500/5 p-2 text-[10px] text-amber-100/80">
                    Manual quotation {created.quotation_ref}:{' '}
                    <span className="font-mono">
                      {money(created.quotation_amount_cents, created.currency)}
                    </span>
                  </div>
                )}
              </div>

              {created.status === 'draft' && (
                <div className="rounded-xl border border-brand-500/25 bg-brand-500/5 p-3">
                  <p className="text-[10px] leading-relaxed text-ink-300">
                    <CheckCircle2 className="mr-1 inline h-3 w-3 text-brand-300" />
                    Draft prepared. Nothing has been ordered or charged yet. Confirm explicitly to{' '}
                    {createdQuoteBased
                      ? 'submit a quotation request; the company will prepare a manual quotation.'
                      : 'submit the order request; payment is handled manually/offline with the company.'}
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={actionBusy !== null}
                      onClick={() => void act('confirm')}
                      className="sp-btn-primary px-3 py-1.5 text-[10px]"
                    >
                      {actionBusy === 'confirm' ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <CheckCircle2 className="h-3 w-3" />
                      )}
                      Confirm and submit
                    </button>
                    <button
                      type="button"
                      disabled={actionBusy !== null}
                      onClick={() => void act('cancel')}
                      className="sp-btn-secondary px-3 py-1.5 text-[10px]"
                    >
                      <XCircle className="h-3 w-3" /> Discard draft
                    </button>
                  </div>
                </div>
              )}

              {created.status === 'quotation_requested' && (
                <p className="rounded-xl border border-emerald-500/25 bg-emerald-500/5 p-3 text-[10px] leading-relaxed text-emerald-100/80">
                  <CheckCircle2 className="mr-1 inline h-3 w-3" />
                  Submitted as a quotation request{created.submitted_at ? ` on ${formatDateTime(created.submitted_at)}` : ''}.
                  The company will review your requirements and prepare a manual quotation. No price
                  has been fixed and no payment has been taken. Track it in the Orders tab.
                </p>
              )}
              {created.status === 'quotation_sent' && (
                <p className="rounded-xl border border-amber-500/25 bg-amber-500/5 p-3 text-[10px] leading-relaxed text-amber-100/80">
                  A manual quotation has been sent. Open the Orders tab to review and accept it.
                </p>
              )}
              {created.status === 'pending_payment' && (
                <p className="rounded-xl border border-emerald-500/25 bg-emerald-500/5 p-3 text-[10px] leading-relaxed text-emerald-100/80">
                  <CheckCircle2 className="mr-1 inline h-3 w-3" />
                  Submitted. Payment is manual/offline — no online payment has been taken. The
                  company will contact you about the next steps. Track this order in the Orders tab.
                </p>
              )}
              {created.status === 'cancelled' && (
                <p className="rounded-xl border border-rose-500/25 bg-rose-500/5 p-3 text-[10px] leading-relaxed text-rose-100/80">
                  This draft was discarded. Nothing was submitted or charged.
                </p>
              )}

              {actionError && (
                <p role="alert" className="text-[10px] text-rose-300">
                  {actionError}
                </p>
              )}

              <div className="flex justify-end">
                <button type="button" onClick={onClose} className="sp-btn-secondary px-3 py-1.5 text-[10px]">
                  Close
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
