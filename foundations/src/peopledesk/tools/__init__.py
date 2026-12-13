from fastmcp import FastMCP

from peopledesk.tools import employees, leave, onboarding, payslips


def register_all(mcp: FastMCP) -> None:
    for module in (leave, payslips, employees, onboarding):
        module.register(mcp)
