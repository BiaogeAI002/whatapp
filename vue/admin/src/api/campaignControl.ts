import { api, type CampaignView, type Envelope } from '@wa/api-client'

type CampaignControlAction = 'pause' | 'resume' | 'cancel'

function controlCampaign(
  id: string,
  action: CampaignControlAction,
  version: number,
  body?: unknown,
) {
  return api.request<Envelope<CampaignView>>(
    `/api/v1/campaigns/${encodeURIComponent(id)}/${action}`,
    body === undefined
      ? { method: 'POST' }
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        },
    { csrf: true, ifMatch: `"${version}"` },
  )
}

export function pauseCampaign(id: string, version: number) {
  return controlCampaign(id, 'pause', version)
}

export function resumeCampaign(
  id: string,
  version: number,
  scheduledAt: string | null = null,
) {
  return controlCampaign(id, 'resume', version, { scheduled_at: scheduledAt })
}

export function cancelCampaign(id: string, version: number) {
  return controlCampaign(id, 'cancel', version)
}
