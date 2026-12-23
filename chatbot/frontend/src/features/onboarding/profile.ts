import type { ProfileInput } from '../../api'

export type Field = keyof ProfileInput
export type Draft = Record<Field, string>
export type Errors = Partial<Draft>

export const labels: Draft = {
  business_name: 'Business name',
  industry: 'Industry',
  location: 'City / Location',
  preferred_language: 'Preferred language',
  description: 'Business description',
  target_audience: 'Target audience',
  marketing_objective: 'Marketing objective',
  marketing_budget: 'Marketing budget',
  currency: 'Currency',
}

export const limits: Partial<Record<Field, number>> = {
  business_name: 120, industry: 100, location: 150, preferred_language: 60,
  description: 500, target_audience: 500, marketing_objective: 250,
}

export const choices = {
  industry: [
    'Retail & e-commerce', 'Food & beverage', 'Health & wellness', 'Beauty & personal care',
    'Fashion & apparel', 'Education', 'Technology', 'Professional services', 'Travel & hospitality',
    'Real estate', 'Arts & entertainment', 'Home & local services', 'Manufacturing',
  ],
  preferred_language: ['English', 'French', 'Arabic', 'Moroccan Arabic (Darija)', 'Spanish', 'German', 'Portuguese', 'Italian'],
  marketing_objective: [
    'Increase brand awareness', 'Drive website traffic', 'Generate leads', 'Increase sales',
    'Attract local customers', 'Improve customer retention', 'Grow social engagement',
  ],
  currency: ['MAD', 'USD', 'EUR', 'GBP', 'CAD', 'AED', 'SAR', 'AUD', 'CHF', 'EGP', 'INR', 'ZAR'],
}

export const sections: { title: string; fields: Field[] }[] = [
  { title: 'Business details', fields: ['business_name', 'industry', 'location', 'preferred_language', 'description'] },
  { title: 'Marketing goals', fields: ['target_audience', 'marketing_objective', 'marketing_budget'] },
]

export const checklist: { title: string; fields: Field[] }[] = [
  { title: 'Business name & industry', fields: ['business_name', 'industry'] },
  { title: 'Location & language', fields: ['location', 'preferred_language'] },
  { title: 'Target audience', fields: ['target_audience'] },
  { title: 'Marketing objective', fields: ['marketing_objective'] },
  { title: 'Budget & currency', fields: ['marketing_budget', 'currency'] },
]

export function draftFrom(profile?: ProfileInput): Draft {
  return {
    business_name: profile?.business_name ?? '',
    industry: profile?.industry ?? '',
    location: profile?.location ?? '',
    preferred_language: profile?.preferred_language ?? '',
    description: profile?.description ?? '',
    target_audience: profile?.target_audience ?? '',
    marketing_objective: profile?.marketing_objective ?? '',
    marketing_budget: profile ? String(profile.marketing_budget) : '',
    currency: profile?.currency ?? 'MAD',
  }
}

export function validate(draft: Draft): Errors {
  const errors: Errors = {}
  for (const field of Object.keys(labels) as Field[]) {
    if (field !== 'description' && !draft[field].trim()) {
      errors[field] = 'This field is required.'
    }
  }
  if (!errors.marketing_budget && !/^\d+(\.\d{1,2})?$/.test(draft.marketing_budget.trim())) {
    errors.marketing_budget = 'Enter a non-negative amount with up to two decimals.'
  } else if (Number(draft.marketing_budget) > 9999999999.99) {
    errors.marketing_budget = 'Enter an amount below 10 billion.'
  }
  return errors
}

export function toInput(draft: Draft): ProfileInput {
  return {
    ...draft,
    description: draft.description.trim() || null,
    marketing_budget: Number(draft.marketing_budget),
  }
}

export function focusField(field: Field) {
  const input = document.getElementById(field)
  input?.focus({ preventScroll: true })
  input?.scrollIntoView({ block: 'center' })
}
