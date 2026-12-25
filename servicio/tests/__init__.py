import os

# La mayoría de las pruebas entra con administradores sin TOTP. El segundo factor obligatorio, que es
# el comportamiento por defecto, se prueba en test_super_admin.py.
os.environ.setdefault("MFA_ESTRICTO", "0")
