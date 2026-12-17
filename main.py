from mistralai import agents

from tools import (
    INSTRUCCIONES,
    agregar_producto,
    confirmar_orden,
    consultar_orden,
    listar_productos,
    quitar_producto,
    registrar_ubicacion,
    transferir_a_asesor,
    ver_borrador,
    verificar_contacto,
)

agent = agents.Agent(
    model="mistral-small-latest",
    name="merb-atencion",
    instructions=INSTRUCCIONES,
    tools=[
        verificar_contacto,
        listar_productos,
        agregar_producto,
        ver_borrador,
        quitar_producto,
        confirmar_orden,
        consultar_orden,
        registrar_ubicacion,
        transferir_a_asesor,
    ],
)

if __name__ == "__main__":
    import asyncio

    async def main() -> None:
        state = await agent.run("Hola, quiero ver el catálogo")
        print(state.text)

    asyncio.run(main())
