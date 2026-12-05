use anchor_lang::prelude::*;
use anchor_spl::token::{self, Mint, Token, TokenAccount, Transfer};

declare_id!("EAUBdKgrigFkMsim4gWCFh1JWCjQtEqh28bQ5adbKfCZ");

const SECONDS_PER_DAY: i64 = 86_400;

#[program]
pub mod gaia_mandate {
    use super::*;

    /// Create a spending mandate PDA and its program-controlled SPL token vault.
    pub fn create_mandate(
        ctx: Context<CreateMandate>,
        mandate_id_hash: [u8; 32],
        executor: Pubkey,
        merchant: Pubkey,
        max_order_minor: u64,
        daily_limit_minor: u64,
        expires_at: i64,
    ) -> Result<()> {
        let now = Clock::get()?.unix_timestamp;
        require!(max_order_minor > 0, GaiaError::InvalidAmount);
        require!(daily_limit_minor >= max_order_minor, GaiaError::InvalidLimits);
        require!(expires_at > now, GaiaError::InvalidExpiry);

        let mandate = &mut ctx.accounts.mandate;
        mandate.owner = ctx.accounts.owner.key();
        mandate.executor = executor;
        mandate.merchant = merchant;
        mandate.mint = ctx.accounts.mint.key();
        mandate.vault = ctx.accounts.vault.key();
        mandate.mandate_id_hash = mandate_id_hash;
        mandate.version = 1;
        mandate.max_order_minor = max_order_minor;
        mandate.daily_limit_minor = daily_limit_minor;
        mandate.spent_today_minor = 0;
        mandate.day_window = now.div_euclid(SECONDS_PER_DAY);
        mandate.expires_at = expires_at;
        mandate.revoked = false;
        mandate.revoked_at = 0;
        mandate.bump = ctx.bumps.mandate;

        emit!(MandateCreated {
            mandate: mandate.key(),
            owner: mandate.owner,
            executor: mandate.executor,
            merchant: mandate.merchant,
            mint: mandate.mint,
            max_order_minor,
            daily_limit_minor,
            expires_at,
        });

        Ok(())
    }

    /// Fund the mandate's program-controlled vault with test SPL tokens.
    pub fn fund_vault(ctx: Context<FundVault>, amount_minor: u64) -> Result<()> {
        require!(amount_minor > 0, GaiaError::InvalidAmount);
        require!(!ctx.accounts.mandate.revoked, GaiaError::MandateRevoked);

        let cpi_accounts = Transfer {
            from: ctx.accounts.owner_token_account.to_account_info(),
            to: ctx.accounts.vault.to_account_info(),
            authority: ctx.accounts.owner.to_account_info(),
        };
        let cpi_ctx = CpiContext::new(ctx.accounts.token_program.to_account_info(), cpi_accounts);
        token::transfer(cpi_ctx, amount_minor)?;

        Ok(())
    }

    /// Enforce mandate rules on-chain and atomically transfer tokens from the vault to the merchant.
    pub fn execute_payment(
        ctx: Context<ExecutePayment>,
        order_id_hash: [u8; 32],
        amount_minor: u64,
        audit_commitment: [u8; 32],
    ) -> Result<()> {
        let now = Clock::get()?.unix_timestamp;
        let current_day = now.div_euclid(SECONDS_PER_DAY);

        require!(amount_minor > 0, GaiaError::InvalidAmount);
        require!(!ctx.accounts.mandate.revoked, GaiaError::MandateRevoked);
        require!(now < ctx.accounts.mandate.expires_at, GaiaError::MandateExpired);
        require!(
            amount_minor <= ctx.accounts.mandate.max_order_minor,
            GaiaError::OrderOverLimit
        );
        require!(
            ctx.accounts.vault.amount >= amount_minor,
            GaiaError::InsufficientVaultBalance
        );

        let spent_today = if current_day > ctx.accounts.mandate.day_window {
            0
        } else {
            ctx.accounts.mandate.spent_today_minor
        };
        let new_spent_today = spent_today
            .checked_add(amount_minor)
            .ok_or(GaiaError::MathOverflow)?;
        require!(
            new_spent_today <= ctx.accounts.mandate.daily_limit_minor,
            GaiaError::DailyLimitExceeded
        );

        let owner_key = ctx.accounts.mandate.owner;
        let id_hash = ctx.accounts.mandate.mandate_id_hash;
        let bump = ctx.accounts.mandate.bump;
        let mandate_key = ctx.accounts.mandate.key();
        let merchant_key = ctx.accounts.mandate.merchant;
        let mint_key = ctx.accounts.mandate.mint;

        {
            let mandate = &mut ctx.accounts.mandate;
            mandate.day_window = current_day;
            mandate.spent_today_minor = new_spent_today;
        }

        let signer_seeds: &[&[&[u8]]] = &[&[
            b"mandate",
            owner_key.as_ref(),
            id_hash.as_ref(),
            &[bump],
        ]];
        let cpi_accounts = Transfer {
            from: ctx.accounts.vault.to_account_info(),
            to: ctx.accounts.merchant_token_account.to_account_info(),
            authority: ctx.accounts.mandate.to_account_info(),
        };
        let cpi_ctx = CpiContext::new_with_signer(
            ctx.accounts.token_program.to_account_info(),
            cpi_accounts,
            signer_seeds,
        );
        token::transfer(cpi_ctx, amount_minor)?;

        let receipt = &mut ctx.accounts.order_receipt;
        receipt.mandate = mandate_key;
        receipt.order_id_hash = order_id_hash;
        receipt.merchant = merchant_key;
        receipt.mint = mint_key;
        receipt.amount_minor = amount_minor;
        receipt.audit_commitment = audit_commitment;
        receipt.paid_at = now;
        receipt.bump = ctx.bumps.order_receipt;

        emit!(PaymentExecuted {
            mandate: mandate_key,
            order_receipt: receipt.key(),
            order_id_hash,
            merchant: merchant_key,
            mint: mint_key,
            amount_minor,
            audit_commitment,
            paid_at: now,
        });

        Ok(())
    }

    /// Permanently revoke a mandate so no further payments can be executed.
    pub fn revoke_mandate(ctx: Context<RevokeMandate>) -> Result<()> {
        let now = Clock::get()?.unix_timestamp;
        let mandate = &mut ctx.accounts.mandate;
        require!(!mandate.revoked, GaiaError::MandateRevoked);

        mandate.revoked = true;
        mandate.revoked_at = now;

        emit!(MandateRevokedEvent {
            mandate: mandate.key(),
            owner: mandate.owner,
            revoked_at: now,
        });

        Ok(())
    }

    /// Withdraw remaining tokens from the vault back to the owner's token account.
    pub fn withdraw_vault(ctx: Context<WithdrawVault>, amount_minor: u64) -> Result<()> {
        require!(amount_minor > 0, GaiaError::InvalidAmount);
        require!(
            ctx.accounts.vault.amount >= amount_minor,
            GaiaError::InsufficientVaultBalance
        );

        let owner_key = ctx.accounts.mandate.owner;
        let id_hash = ctx.accounts.mandate.mandate_id_hash;
        let bump = ctx.accounts.mandate.bump;
        let signer_seeds: &[&[&[u8]]] = &[&[
            b"mandate",
            owner_key.as_ref(),
            id_hash.as_ref(),
            &[bump],
        ]];

        let cpi_accounts = Transfer {
            from: ctx.accounts.vault.to_account_info(),
            to: ctx.accounts.owner_token_account.to_account_info(),
            authority: ctx.accounts.mandate.to_account_info(),
        };
        let cpi_ctx = CpiContext::new_with_signer(
            ctx.accounts.token_program.to_account_info(),
            cpi_accounts,
            signer_seeds,
        );
        token::transfer(cpi_ctx, amount_minor)?;

        Ok(())
    }
}

#[derive(Accounts)]
#[instruction(mandate_id_hash: [u8; 32])]
pub struct CreateMandate<'info> {
    #[account(mut)]
    pub owner: Signer<'info>,
    pub mint: Account<'info, Mint>,
    #[account(
        init,
        payer = owner,
        space = 8 + Mandate::INIT_SPACE,
        seeds = [b"mandate", owner.key().as_ref(), mandate_id_hash.as_ref()],
        bump
    )]
    pub mandate: Account<'info, Mandate>,
    #[account(
        init,
        payer = owner,
        seeds = [b"vault", mandate.key().as_ref()],
        bump,
        token::mint = mint,
        token::authority = mandate
    )]
    pub vault: Account<'info, TokenAccount>,
    pub system_program: Program<'info, System>,
    pub token_program: Program<'info, Token>,
    pub rent: Sysvar<'info, Rent>,
}

#[derive(Accounts)]
pub struct FundVault<'info> {
    #[account(mut)]
    pub owner: Signer<'info>,
    #[account(
        has_one = owner @ GaiaError::UnauthorizedOwner,
        has_one = mint @ GaiaError::InvalidMint,
        has_one = vault
    )]
    pub mandate: Account<'info, Mandate>,
    pub mint: Account<'info, Mint>,
    #[account(
        mut,
        constraint = owner_token_account.owner == owner.key() @ GaiaError::UnauthorizedOwner,
        constraint = owner_token_account.mint == mint.key() @ GaiaError::InvalidMint
    )]
    pub owner_token_account: Account<'info, TokenAccount>,
    #[account(
        mut,
        constraint = vault.owner == mandate.key()
    )]
    pub vault: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
}

#[derive(Accounts)]
#[instruction(order_id_hash: [u8; 32])]
pub struct ExecutePayment<'info> {
    #[account(mut)]
    pub executor: Signer<'info>,
    #[account(
        mut,
        seeds = [b"mandate", mandate.owner.as_ref(), mandate.mandate_id_hash.as_ref()],
        bump = mandate.bump,
        has_one = executor @ GaiaError::UnauthorizedExecutor,
        has_one = merchant @ GaiaError::InvalidMerchant,
        has_one = mint @ GaiaError::InvalidMint,
        has_one = vault
    )]
    pub mandate: Account<'info, Mandate>,
    /// CHECK: Verified via has_one = merchant on the mandate account.
    pub merchant: UncheckedAccount<'info>,
    pub mint: Account<'info, Mint>,
    #[account(
        mut,
        constraint = vault.owner == mandate.key(),
        constraint = vault.mint == mint.key() @ GaiaError::InvalidMint
    )]
    pub vault: Account<'info, TokenAccount>,
    #[account(
        mut,
        constraint = merchant_token_account.owner == merchant.key() @ GaiaError::InvalidMerchant,
        constraint = merchant_token_account.mint == mint.key() @ GaiaError::InvalidMint
    )]
    pub merchant_token_account: Account<'info, TokenAccount>,
    #[account(
        init,
        payer = executor,
        space = 8 + OrderReceipt::INIT_SPACE,
        seeds = [b"order", mandate.key().as_ref(), order_id_hash.as_ref()],
        bump
    )]
    pub order_receipt: Account<'info, OrderReceipt>,
    pub system_program: Program<'info, System>,
    pub token_program: Program<'info, Token>,
}

#[derive(Accounts)]
pub struct RevokeMandate<'info> {
    pub owner: Signer<'info>,
    #[account(
        mut,
        seeds = [b"mandate", mandate.owner.as_ref(), mandate.mandate_id_hash.as_ref()],
        bump = mandate.bump,
        has_one = owner @ GaiaError::UnauthorizedOwner
    )]
    pub mandate: Account<'info, Mandate>,
}

#[derive(Accounts)]
pub struct WithdrawVault<'info> {
    pub owner: Signer<'info>,
    #[account(
        seeds = [b"mandate", mandate.owner.as_ref(), mandate.mandate_id_hash.as_ref()],
        bump = mandate.bump,
        has_one = owner @ GaiaError::UnauthorizedOwner,
        has_one = mint @ GaiaError::InvalidMint,
        has_one = vault
    )]
    pub mandate: Account<'info, Mandate>,
    pub mint: Account<'info, Mint>,
    #[account(
        mut,
        constraint = vault.owner == mandate.key()
    )]
    pub vault: Account<'info, TokenAccount>,
    #[account(
        mut,
        constraint = owner_token_account.owner == owner.key() @ GaiaError::UnauthorizedOwner,
        constraint = owner_token_account.mint == mint.key() @ GaiaError::InvalidMint
    )]
    pub owner_token_account: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
}

#[account]
#[derive(InitSpace)]
pub struct Mandate {
    pub owner: Pubkey,
    pub executor: Pubkey,
    pub merchant: Pubkey,
    pub mint: Pubkey,
    pub vault: Pubkey,
    pub mandate_id_hash: [u8; 32],
    pub version: u32,
    pub max_order_minor: u64,
    pub daily_limit_minor: u64,
    pub spent_today_minor: u64,
    pub day_window: i64,
    pub expires_at: i64,
    pub revoked: bool,
    pub revoked_at: i64,
    pub bump: u8,
}

#[account]
#[derive(InitSpace)]
pub struct OrderReceipt {
    pub mandate: Pubkey,
    pub order_id_hash: [u8; 32],
    pub merchant: Pubkey,
    pub mint: Pubkey,
    pub amount_minor: u64,
    pub audit_commitment: [u8; 32],
    pub paid_at: i64,
    pub bump: u8,
}

#[event]
pub struct MandateCreated {
    pub mandate: Pubkey,
    pub owner: Pubkey,
    pub executor: Pubkey,
    pub merchant: Pubkey,
    pub mint: Pubkey,
    pub max_order_minor: u64,
    pub daily_limit_minor: u64,
    pub expires_at: i64,
}

#[event]
pub struct PaymentExecuted {
    pub mandate: Pubkey,
    pub order_receipt: Pubkey,
    pub order_id_hash: [u8; 32],
    pub merchant: Pubkey,
    pub mint: Pubkey,
    pub amount_minor: u64,
    pub audit_commitment: [u8; 32],
    pub paid_at: i64,
}

#[event]
pub struct MandateRevokedEvent {
    pub mandate: Pubkey,
    pub owner: Pubkey,
    pub revoked_at: i64,
}

#[error_code]
pub enum GaiaError {
    #[msg("Amount must be greater than zero")]
    InvalidAmount,
    #[msg("Daily limit must be greater than or equal to max order limit")]
    InvalidLimits,
    #[msg("Expiry timestamp must be in the future")]
    InvalidExpiry,
    #[msg("Mandate has been revoked")]
    MandateRevoked,
    #[msg("Mandate has expired")]
    MandateExpired,
    #[msg("Caller is not the authorized mandate executor")]
    UnauthorizedExecutor,
    #[msg("Caller is not the mandate owner")]
    UnauthorizedOwner,
    #[msg("Merchant does not match the mandate")]
    InvalidMerchant,
    #[msg("Token mint does not match the mandate")]
    InvalidMint,
    #[msg("Order amount exceeds per-order mandate cap")]
    OrderOverLimit,
    #[msg("Order amount exceeds remaining daily mandate limit")]
    DailyLimitExceeded,
    #[msg("Vault balance is insufficient for this transfer")]
    InsufficientVaultBalance,
    #[msg("Arithmetic overflow while updating spent total")]
    MathOverflow,
}
