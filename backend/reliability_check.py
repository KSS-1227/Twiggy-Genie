import asyncio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def reliability_test():
    print("=== MCP SERVER RELIABILITY CHECK ===\n")
    
    # Create token
    async with httpx.AsyncClient() as http:
        r = await http.post('https://backend-production-97372039.up.railway.app/api/eval/token',
            json={'diet':'veg','allergens':[],'city':'Mumbai','budget':500})
        token = r.json()['token']
    
    errors = []
    
    # Run 5 sequential requests
    for i in range(1, 6):
        try:
            async with httpx.AsyncClient(headers={'Authorization': f'Bearer {token}'}, timeout=30.0) as client:
                async with streamable_http_client('https://backend-production-97372039.up.railway.app/mcp', http_client=client) as (r, w, _):
                    async with ClientSession(r, w) as s:
                        await s.initialize()
                        
                        # Search
                        search = await s.call_tool('search_restaurants', {'city':'Mumbai','limit':2})
                        if search.isError:
                            errors.append(f"Test {i}: Search error - {search.structuredContent}")
                            print(f"✗ Test {i}: Search failed")
                            continue
                        
                        items = search.structuredContent['items']
                        
                        if items:
                            # Menu
                            rid = items[0]['restaurant_id']
                            menu = await s.call_tool('get_menu', {'restaurant_id':rid,'city':'Mumbai','limit':2})
                            
                            if menu.isError:
                                errors.append(f"Test {i}: Menu error - {menu.structuredContent}")
                                print(f"✗ Test {i}: Menu failed")
                            else:
                                print(f"✓ Test {i}: Search {len(items)} + Menu {len(menu.structuredContent['items'])} - OK")
                        else:
                            print(f"✓ Test {i}: No items (closed) - Connection OK")
        
        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e)
            if 'prepared' in error_msg.lower() or 'statement' in error_msg.lower():
                errors.append(f"Test {i}: PREPARED STATEMENT ERROR - {error_type}")
                print(f"✗ Test {i}: Prepared statement error")
            else:
                errors.append(f"Test {i}: {error_type} - {error_msg[:100]}")
                print(f"✗ Test {i}: {error_type}")
    
    print(f"\nResults: {5 - len(errors)}/5 successful")
    
    if errors:
        print("\nErrors detected:")
        for err in errors:
            print(f"  - {err}")
        return False
    else:
        print("✅ All requests successful - No connection errors")
        return True

asyncio.run(reliability_test())
