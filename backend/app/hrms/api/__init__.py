"""HTTP API of the SpectoV HR system, mounted under /api/v1."""
from app.hrms.api import (ai, ai_features, attendance, auth, comms, dashboard, documents, employees, leave, onboarding, payroll,
                          privacy, recruitment, reports, settings, showcase, talent)

ROUTERS = [auth.router, dashboard.router, employees.router, leave.router, attendance.router, payroll.router,
           comms.router, documents.router, recruitment.router, onboarding.router, talent.router, reports.router,
           settings.router, ai.router, ai_features.router, showcase.router, privacy.router]
