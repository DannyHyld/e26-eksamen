from dotenv import load_dotenv

# Lokalt ligger adgangskoderne i .env. I CI sætter workflowet dem som miljøvariabler,
# og load_dotenv overskriver ikke variabler, der allerede er sat.
load_dotenv()
